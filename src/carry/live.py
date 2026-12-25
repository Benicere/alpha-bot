"""
Carry delta-neutral — adapter de ejecución (I/O: DB, Binance, logs).

Traduce las decisiones puras de core.py a acciones reales: lee el funding
settled de la DB (la misma tabla que alimenta el collector), abre/cierra las
DOS patas (long spot + short perp), cobra el funding cada settlement y persiste
todo en carry_positions / carry_snapshots.

Paper vs live (misma filosofía que el executor de funding, "paper == live con
precios reales"):
- PAPER (default): los precios spot y perp se leen de Binance en tiempo real
  (ccxt read-only, sin keys), pero no se colocan órdenes. El funding cobrado es
  el SETTLED real de la DB. Reproduce fielmente el vivo sin mover plata.
- LIVE (requiere API keys spot+futuros): coloca las dos órdenes de mercado.
  La atomicidad de las dos patas es crítica — si una entra y la otra falla,
  se revierte la que entró (no quedar direccionalmente expuesto, que es lo
  único que el carry promete evitar). Live queda implementado pero detrás del
  flag paper_trading.enabled, sin activar hasta que el autor ponga keys.

Supuesto del modelo documentado (EXP-03): la base spot-perp (diferencia de
precio entre los dos mercados) se asume ~0. En Binance el perp clava al spot
por el propio funding, así que la base es chica; ignorarla hace al paper
ligeramente optimista en la entrada/salida, lo cual queda anotado.
"""

from __future__ import annotations

import logging
from typing import Any
from datetime import datetime, UTC

import ccxt.async_support as ccxt

from src import db
from src.carry import core

log = logging.getLogger("alpha_bot.carry.live")


def _spot_symbol(perp_symbol: str) -> str:
    """'BTC/USDT:USDT' (perp) -> 'BTC/USDT' (spot)."""
    return perp_symbol.split(":")[0]


class CarryExecutor:
    """Abre/cierra posiciones delta-neutral y cobra funding."""

    def __init__(self, cfg: dict, notifier=None):
        self.cfg = cfg
        self.paper_mode = cfg["paper_trading"]["enabled"]
        self.fees = cfg["fees"]
        self._notifier = notifier
        # `Any` y no dejar que se infiera `None`: sin esto, cada uso posterior
        # (load_markets, create_market_order) aparece como "None no tiene ese
        # atributo" y esos cuatro falsos positivos tapan los errores de tipo que
        # sí importan. Es el mismo arreglo que ya tiene src/trend/live.py.
        self._perp: Any = None   # ccxt futures (precios perp; órdenes en live)
        self._spot: Any = None   # ccxt spot (precios spot; órdenes en live)

    async def init(self):
        if self.paper_mode:
            self._perp = ccxt.binance({"options": {"defaultType": "future"},
                                       "enableRateLimit": True})
            self._spot = ccxt.binance({"options": {"defaultType": "spot"},
                                       "enableRateLimit": True})
            await self._perp.load_markets()
            await self._spot.load_markets()
            log.info("CarryExecutor en PAPER — feeds spot+perp en tiempo real")
        else:
            api_key = self.cfg["exchange"].get("api_key", "")
            api_secret = self.cfg["exchange"].get("api_secret", "")
            if not api_key or not api_secret:
                raise ValueError("Carry live requiere API keys (spot + futuros).")
            common = {"apiKey": api_key, "secret": api_secret, "enableRateLimit": True}
            self._perp = ccxt.binance({**common, "options": {"defaultType": "future"}})
            self._spot = ccxt.binance({**common, "options": {"defaultType": "spot"}})
            await self._perp.load_markets()
            await self._spot.load_markets()
            log.info("CarryExecutor en LIVE — Binance spot + futuros")
        self._check_rotation_cost_matches_config()

    def _check_rotation_cost_matches_config(self):
        """El costo de rotación de core.py (constante de la estrategia, igual
        que en el backtest) debe coincidir con los fees del config (fuente
        única, Mandamiento 1). Si alguien cambia infra.yaml y no el core, esto
        lo grita al arrancar en vez de dejar paper y backtest divergiendo en
        silencio (la lección de los fees del 28/05)."""
        f = self.fees
        expected = 2 * (f["taker_pct"] + f["slippage_pct"]) \
            + 2 * (f["spot_taker_pct"] + f["slippage_pct"])
        if abs(expected - core.ROTATION_COST_PCT) > 1e-6:
            log.warning(
                "VALIDACION CARRY: costo de rotación del core (%.4f%%) != "
                "derivado del config (%.4f%%). Alinear core.ROTATION_COST_PCT "
                "con config/infra.yaml > fees y re-validar el backtest.",
                core.ROTATION_COST_PCT, expected,
            )

    async def close(self):
        for ex in (self._perp, self._spot):
            if ex:
                await ex.close()
        # Se crean en `init()` (abrir la conexion es async). Anotados explicito
        # para que sus usos no aparezcan como "None no tiene ese atributo".
        self._perp: Any = None
        self._spot: Any = None

    async def _price(self, exchange, symbol: str) -> float | None:
        try:
            t = await exchange.fetch_ticker(symbol)
            return t["last"]
        except Exception as e:
            log.warning("Falló precio de %s: %s", symbol, e)
            return None

    # ---- datos para la decisión (funding settled 30d desde DB) --------------

    async def cum_funding_30d(self, symbols: list[str]) -> dict[str, float]:
        """Suma del funding settled de los últimos LOOKBACK_DAYS por símbolo.

        Lee de funding_rates (settled, mantenida por el collector). Una sola
        query batch (no N+1): patrón del fix del 28/05 en signals/live.
        """
        rows = await db.fetch_all(
            """
            SELECT symbol, COALESCE(SUM(rate), 0) AS cum
            FROM funding_rates
            WHERE symbol = ANY(%s)
              AND timestamp >= NOW() - (%s || ' days')::interval
            GROUP BY symbol
            """,
            (symbols, core.LOOKBACK_DAYS),
        )
        return {r["symbol"]: float(r["cum"]) for r in rows}

    async def latest_funding_rate(self, symbol: str) -> float | None:
        """Última tasa settled del par (para cobrar el settlement del ciclo)."""
        row = await db.fetch_required(
            "SELECT rate, timestamp FROM funding_rates WHERE symbol = %s "
            "ORDER BY timestamp DESC LIMIT 1",
            (symbol,),
        )
        return float(row["rate"]) if row else None

    # ---- apertura / cierre de las 2 patas -----------------------------------

    async def open_carry(self, symbol: str, notional_usd: float,
                         signal_reason: str) -> dict | None:
        """Abre long spot + short perp por `notional_usd` cada pata."""
        spot_sym = _spot_symbol(symbol)
        perp_price = await self._price(self._perp, symbol)
        spot_price = await self._price(self._spot, spot_sym)
        if perp_price is None or spot_price is None:
            log.error("No se pudo abrir carry %s: falta precio (perp=%s spot=%s)",
                      symbol, perp_price, spot_price)
            return None

        entry_cost = core.rotation_cost(notional_usd * 2, full=False)
        now = datetime.now(UTC)

        if not self.paper_mode:
            ok = await self._open_legs_live(symbol, spot_sym, notional_usd,
                                            perp_price, spot_price)
            if not ok:
                return None

        row = await db.fetch_required(
            """
            INSERT INTO carry_positions
                (symbol, entry_time, spot_entry_price, perp_entry_price,
                 notional_usd, entry_cost_usd, is_paper)
            VALUES (%s, %s, %s, %s, %s, %s, %s)
            RETURNING id
            """,
            (symbol, now, spot_price, perp_price, notional_usd, entry_cost,
             self.paper_mode),
        )
        pos = {
            "id": row["id"], "symbol": symbol, "entry_time": now,
            "spot_entry_price": spot_price, "perp_entry_price": perp_price,
            "notional_usd": notional_usd, "entry_cost_usd": entry_cost,
            "funding_collected_usd": 0.0, "funding_settlements": 0,
        }
        log.info("ABRIÓ carry %s notional/pata=$%.2f spot=%.4f perp=%.4f costo=$%.2f [%s] — %s",
                 symbol, notional_usd, spot_price, perp_price, entry_cost,
                 "PAPER" if self.paper_mode else "LIVE", signal_reason)
        if self._notifier:
            try:
                await self._notifier.send_message(
                    f"🟢 <b>Carry abierto</b>: {symbol}\n"
                    f"Notional/pata: ${notional_usd:.2f} (long spot + short perp)\n"
                    f"<i>{signal_reason}</i>"
                )
            except Exception as e:
                log.warning("Telegram open_carry falló: %s", e)
        return pos

    async def close_carry(self, pos: dict, reason: str) -> dict | None:
        """Cierra las dos patas y realiza el neto."""
        symbol = pos["symbol"]
        spot_sym = _spot_symbol(symbol)
        perp_price = await self._price(self._perp, symbol)
        spot_price = await self._price(self._spot, spot_sym)
        if perp_price is None or spot_price is None:
            log.error("No se pudo cerrar carry %s: falta precio", symbol)
            return None

        exit_cost = core.rotation_cost(pos["notional_usd"] * 2, full=False)
        funding = float(pos.get("funding_collected_usd", 0.0))
        net = funding - float(pos["entry_cost_usd"]) - exit_cost
        now = datetime.now(UTC)

        if not self.paper_mode:
            await self._close_legs_live(symbol, spot_sym, pos)

        await db.execute(
            """
            UPDATE carry_positions SET
                exit_time = %s, spot_exit_price = %s, perp_exit_price = %s,
                exit_cost_usd = %s, net_pnl_usd = %s, exit_reason = %s
            WHERE id = %s
            """,
            (now, spot_price, perp_price, exit_cost, net, reason, pos["id"]),
        )
        log.info("CERRÓ carry %s reason=%s funding=$%.2f costos=$%.2f neto=$%.2f [%s]",
                 symbol, reason, funding,
                 float(pos["entry_cost_usd"]) + exit_cost, net,
                 "PAPER" if self.paper_mode else "LIVE")
        if self._notifier:
            try:
                await self._notifier.send_message(
                    f"🔴 <b>Carry cerrado</b>: {symbol}\n"
                    f"Funding cobrado: ${funding:.2f} | Neto: ${net:.2f}\n"
                    f"<i>{reason}</i>"
                )
            except Exception as e:
                log.warning("Telegram close_carry falló: %s", e)
        pos.update({"exit_time": now, "net_pnl_usd": net, "exit_cost_usd": exit_cost})
        return pos

    async def collect_funding(self, pos: dict, funding_rate: float) -> float:
        """Cobra (o paga) el funding de un settlement sobre el notional del perp."""
        pnl = core.funding_pnl(float(pos["notional_usd"]), funding_rate)
        await db.execute(
            """
            UPDATE carry_positions SET
                funding_collected_usd = funding_collected_usd + %s,
                funding_settlements = funding_settlements + 1
            WHERE id = %s
            """,
            (pnl, pos["id"]),
        )
        pos["funding_collected_usd"] = float(pos.get("funding_collected_usd", 0.0)) + pnl
        pos["funding_settlements"] = int(pos.get("funding_settlements", 0)) + 1
        log.info("Carry %s cobró funding settlement: rate=%+.4f%% pnl=$%.4f (total $%.2f)",
                 pos["symbol"], funding_rate * 100, pnl, pos["funding_collected_usd"])
        return pnl

    async def get_open_position(self) -> dict | None:
        """La posición de carry abierta (MVP: una sola a la vez)."""
        row = await db.fetch_required(
            "SELECT * FROM carry_positions WHERE exit_time IS NULL "
            "AND is_paper = %s ORDER BY entry_time DESC LIMIT 1",
            (self.paper_mode,),
        )
        return dict(row) if row else None

    # ---- patas reales (solo live) -------------------------------------------

    async def _open_legs_live(self, perp_sym, spot_sym, notional, perp_px, spot_px) -> bool:
        """Abre las dos patas con reversión si una falla (atomicidad)."""
        spot_qty = notional / spot_px
        perp_qty = notional / perp_px
        try:
            await self._spot.create_market_buy_order(spot_sym, spot_qty)
        except Exception as e:
            log.error("Carry live: falló pata spot %s: %s — no se abre perp", spot_sym, e)
            return False
        try:
            await self._perp.create_market_order(perp_sym, "sell", perp_qty)
        except Exception as e:
            log.error("Carry live: falló pata perp %s: %s — REVIRTIENDO spot", perp_sym, e)
            try:
                await self._spot.create_market_sell_order(spot_sym, spot_qty)
            except Exception as e2:
                log.error("CRÍTICO: no se pudo revertir la pata spot %s: %s "
                          "— EXPOSICIÓN DIRECCIONAL, intervención manual", spot_sym, e2)
                if self._notifier:
                    await self._notifier.send_message(
                        f"🚨 <b>CARRY: exposición direccional en {spot_sym}</b> — "
                        f"pata spot abierta, perp falló, reversión falló. Intervenir."
                    )
            return False
        return True

    async def _close_legs_live(self, perp_sym, spot_sym, pos):
        spot_qty = float(pos["notional_usd"]) / float(pos["spot_entry_price"])
        perp_qty = float(pos["notional_usd"]) / float(pos["perp_entry_price"])
        try:
            await self._spot.create_market_sell_order(spot_sym, spot_qty)
        except Exception as e:
            log.error("Carry live: falló cerrar spot %s: %s", spot_sym, e)
        try:
            await self._perp.create_market_order(perp_sym, "buy", perp_qty,
                                                 params={"reduceOnly": True})
        except Exception as e:
            log.error("Carry live: falló cerrar perp %s: %s", perp_sym, e)
