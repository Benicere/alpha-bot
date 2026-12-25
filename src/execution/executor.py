"""
Trade Executor.

Handles order placement for both paper trading and live modes.
Paper mode uses real-time Binance prices (same as live) but doesn't place orders.
Live mode uses ccxt to place orders on Binance Futures.

Nota sobre leverage: el bot NO usa leverage. La estrategia es funding rate
mean reversion — el edge viene de la mecanica del mercado, no de amplificar
con dinero prestado. Si en el futuro se quisiera leverage, requiere re-validar
con backtest (que tampoco lo modela) y un cambio consciente al codigo.
"""

import logging
from typing import Any
from datetime import datetime, UTC

import ccxt.async_support as ccxt

from src import db

log = logging.getLogger("alpha_bot.execution.executor")


class Executor:
    """Manages order execution in paper or live mode."""

    def __init__(self, cfg: dict, notifier=None):
        self.cfg = cfg
        self.paper_mode = cfg["paper_trading"]["enabled"]
        self.fees = cfg["fees"]
        # `Any` por lo mismo que `_price_exchange`: se crea en init() y sin la
        # anotacion mypy lo infiere como None, tapando errores reales con
        # falsos positivos. Quedo a medio anotar cuando se hizo el otro.
        self._exchange: Any = None
        # Init tardío (abrir la conexión es async). Anotado explícito para que
        # sus usos no aparezcan como "None no tiene ese atributo": esos falsos
        # positivos tapan los errores de tipo que sí importan.
        self._price_exchange: Any = None  # read-only, para precios en paper
        self._notifier = notifier  # TelegramNotifier (optional)

    async def init(self):
        """Initialize exchange connections."""
        if not self.paper_mode:
            api_key = self.cfg["exchange"].get("api_key", "")
            api_secret = self.cfg["exchange"].get("api_secret", "")

            if not api_key or not api_secret:
                raise ValueError("Binance API keys required for live trading. Set in .env file.")

            self._exchange = ccxt.binance({
                "apiKey": api_key,
                "secret": api_secret,
                "options": {"defaultType": "future"},
                "enableRateLimit": True,
            })
            await self._exchange.load_markets()
            log.info("Live exchange initialized (Binance Futures)")
        else:
            # Paper mode: read-only connection for real-time prices
            self._price_exchange = ccxt.binance({
                "options": {"defaultType": "future"},
                "enableRateLimit": True,
            })
            await self._price_exchange.load_markets()
            log.info("Paper trading mode — real-time price feed initialized")

        # Validacion de fuentes externas criticas (fees, filtros del exchange).
        # Si algo difiere, el bot ALERTA y sigue operando con el valor del
        # config (el "ultimo valor valido conocido"); nunca degrada en
        # silencio ni se auto-modifica.
        try:
            await self._validate_exchange_meta()
        except Exception as e:
            log.warning("No se pudo validar fees/filtros contra el exchange: %s", e)

    async def _validate_exchange_meta(self) -> list[str]:
        """
        Compara los fees del config y los filtros de orden (min notional,
        lot size) contra los metadatos del exchange ya cargados por
        load_markets(). Mecanismo de refresco/validacion pedido el 10/06/2026:
        toda fuente externa critica se re-chequea en cada arranque del bot
        (y el healthcheck horario vigila el funding por separado).

        Por que solo alerta y no auto-corrige: los fees del config son la
        fuente curada que usan backtest Y bot vivo (Mandamiento 1). Si el
        exchange cambia su tarifario, lo correcto es que un humano actualice
        config/infra.yaml y re-valide el backtest — un bot que se cambia los
        fees solo desincroniza paper de backtest sin que nadie lo note.

        Limite conocido: sin API keys (paper), Binance no expone los fees
        reales de TU cuenta (eso es /fapi/v1/commissionRate, autenticado).
        Aca validamos contra los metadatos de ccxt; en live, con keys, este
        mismo metodo puede extenderse a commissionRate.
        """
        from src import pairs as pair_registry

        exchange = self._exchange or self._price_exchange
        if exchange is None or not getattr(exchange, "markets", None):
            return []

        warnings: list[str] = []
        cfg_taker = self.fees["taker_pct"] / 100.0
        cfg_maker = self.fees.get("maker_pct", 0.02) / 100.0

        for symbol in pair_registry.whitelist():
            market = exchange.markets.get(symbol)
            if not market:
                warnings.append(f"{symbol}: no existe en el exchange (¿deslistado?)")
                continue

            ex_taker = market.get("taker")
            ex_maker = market.get("maker")
            if ex_taker is not None and abs(ex_taker - cfg_taker) > 1e-9:
                warnings.append(
                    f"{symbol}: taker exchange {ex_taker:.4%} != config {cfg_taker:.4%}"
                )
            if ex_maker is not None and abs(ex_maker - cfg_maker) > 1e-9:
                warnings.append(
                    f"{symbol}: maker exchange {ex_maker:.4%} != config {cfg_maker:.4%}"
                )

            limits = market.get("limits") or {}
            min_cost = (limits.get("cost") or {}).get("min")
            # El exit_loop saltea stakes < $10; si el minimo del exchange es
            # mayor, en live las ordenes chicas rebotarian sin que el paper
            # lo haya mostrado.
            if min_cost is not None and min_cost > 10:
                warnings.append(
                    f"{symbol}: min notional del exchange ${min_cost:.0f} > piso de stake $10"
                )

        if warnings:
            # Deduplicar el caso tipico (mismo fee drift en todos los pares)
            fee_warns = [w for w in warnings if "taker" in w or "maker" in w]
            other_warns = [w for w in warnings if w not in fee_warns]
            resumen = []
            if fee_warns:
                resumen.append(
                    f"Fees config vs exchange difieren en {len(fee_warns)} caso(s) — "
                    f"ej: {fee_warns[0]}. El bot sigue usando el config "
                    f"(config/infra.yaml); verificar tarifario y actualizar a mano."
                )
            resumen.extend(other_warns)
            for w in resumen:
                log.warning("VALIDACION EXCHANGE: %s", w)
            if self._notifier:
                try:
                    await self._notifier.send_message(
                        "⚠️ <b>Validación de fees/filtros del exchange</b>\n\n"
                        + "\n".join(f"• {w}" for w in resumen[:6])
                        + "\n\n<i>El bot sigue operando con los valores del config "
                          "(último valor válido). Revisar config/infra.yaml.</i>"
                    )
                except Exception as e:
                    log.warning("No se pudo notificar validacion de exchange: %s", e)
        else:
            log.info(
                "Validacion exchange OK: fees y filtros del config consistentes "
                "con los metadatos del exchange para la whitelist",
            )
        return warnings

    async def close(self):
        """Close exchange connections."""
        if self._exchange:
            await self._exchange.close()
            self._exchange = None
        if self._price_exchange:
            await self._price_exchange.close()
            self._price_exchange = None

    async def get_current_price(self, symbol: str) -> float | None:
        """Get current market price from Binance (both paper and live).

        Si la conexion a Binance falla, ANTES caia silenciosamente a la ultima
        candle 1h de DB. Eso significaba que un SL o TP podia ejecutarse usando
        un precio de hasta 1h de atraso sin que se notara. Desde 29/05/2026 ese
        fallback queda pero loggea WARNING para que se vea en monitoreo y se
        pueda investigar (ej. perdida de conexion sostenida).
        """
        exchange = self._exchange or self._price_exchange
        if exchange:
            try:
                ticker = await exchange.fetch_ticker(symbol)
                return ticker["last"]
            except Exception as e:
                log.warning(
                    "Falló fetch_ticker para %s: %s — usando ultima candle 1h de DB como fallback (precio puede tener hasta 1h de atraso)",
                    symbol, e,
                )

        # Fallback: use latest candle close from DB
        row = await db.fetch_one(
            "SELECT close, timestamp FROM candles WHERE symbol = %s AND timeframe = '1h' "
            "ORDER BY timestamp DESC LIMIT 1",
            (symbol,),
        )
        if not row:
            log.error("No price available for %s (no Binance, no candles en DB)", symbol)
            return None
        log.warning(
            "Usando candle fallback para %s: precio %.6f de %s",
            symbol, row["close"], row["timestamp"],
        )
        return row["close"]

    async def get_ticker_info(self, symbol: str) -> dict | None:
        """Get full ticker info (price, volume, etc.) from Binance."""
        exchange = self._exchange or self._price_exchange
        if not exchange:
            return None
        try:
            return await exchange.fetch_ticker(symbol)
        except Exception as e:
            log.error("Failed to fetch ticker for %s: %s", symbol, e)
            return None

    async def open_position(
        self,
        symbol: str,
        direction: str,
        stake_usd: float,
        signal_id: int | None = None,
        stop_loss_pct: float = 2.0,
        take_profit_pct: float = 4.0,
        equity_usd: float | None = None,
    ) -> dict | None:
        """
        Open a new position.

        Returns trade dict if successful, None if failed.
        """
        # Hard cap: refuse any order that would stake more than the current equity.
        # RiskManager should already block this upstream; this is a last-ditch guard
        # against a bug in sizing logic sending a runaway-large market order.
        if stake_usd <= 0:
            log.error("Refusing to open %s %s: non-positive stake %.2f", direction, symbol, stake_usd)
            return None
        if equity_usd is not None and stake_usd > equity_usd:
            log.error(
                "Refusing to open %s %s: stake $%.2f exceeds equity $%.2f (bug in sizing?)",
                direction, symbol, stake_usd, equity_usd,
            )
            return None

        price = await self.get_current_price(symbol)
        if price is None:
            log.error("Cannot open position: no price for %s", symbol)
            return None

        quantity = stake_usd / price
        fee_pct = (self.fees["taker_pct"] + self.fees["slippage_pct"]) / 100
        entry_fee = stake_usd * fee_pct

        # Calculate SL/TP prices
        if direction == "LONG":
            sl_price = price * (1 - stop_loss_pct / 100)
            tp_price = price * (1 + take_profit_pct / 100)
        else:
            sl_price = price * (1 + stop_loss_pct / 100)
            tp_price = price * (1 - take_profit_pct / 100)

        now = datetime.now(UTC)

        if self.paper_mode:
            # Paper trade: simulate fill at current Binance price
            trade = {
                "symbol": symbol,
                "side": direction,
                "entry_time": now,
                "entry_price": price,
                "quantity": quantity,
                "stop_loss": sl_price,
                "take_profit": tp_price,
                "stake_usd": stake_usd,
                "entry_fee": entry_fee,
                "signal_id": signal_id,
                "is_paper": True,
            }
        else:
            # Live trade via ccxt (sin set_leverage — operamos 1x)
            try:
                side = "buy" if direction == "LONG" else "sell"
                order = await self._exchange.create_market_order(
                    symbol, side, quantity,
                )
                fill_price = order.get("average", price)

                trade = {
                    "symbol": symbol,
                    "side": direction,
                    "entry_time": now,
                    "entry_price": fill_price,
                    "quantity": quantity,
                    "stop_loss": sl_price,
                    "take_profit": tp_price,
                    "stake_usd": stake_usd,
                    "entry_fee": stake_usd * fee_pct,
                    "signal_id": signal_id,
                    "is_paper": False,
                    "order_id": order["id"],
                }
            except Exception as e:
                log.error("Failed to open %s %s: %s", direction, symbol, e)
                return None

        # Store in DB
        trade_id = await self._store_trade_open(trade)
        trade["id"] = trade_id

        # Mark signal as acted on
        if signal_id:
            await db.execute(
                "UPDATE signals SET acted_on = TRUE WHERE id = %s", (signal_id,)
            )

        log.info("OPENED %s %s @ %.4f qty=%.6f stake=$%.2f SL=%.4f TP=%.4f [%s]",
                 direction, symbol, trade["entry_price"], quantity, stake_usd,
                 sl_price, tp_price, "PAPER" if self.paper_mode else "LIVE")

        # Telegram alert
        if self._notifier:
            try:
                await self._notifier.notify_trade_opened(trade)
            except Exception as e:
                log.warning("Telegram notify_trade_opened failed: %s", e)

        return trade

    async def close_position(
        self,
        trade: dict,
        reason: str = "manual",
        exit_price: float | None = None,
    ) -> dict | None:
        """
        Close an open position.

        Returns updated trade dict with PnL.
        """
        symbol = trade["symbol"]

        if exit_price is None:
            exit_price = await self.get_current_price(symbol)
            if exit_price is None:
                log.error("Cannot close: no price for %s", symbol)
                return None

        # Calculate PnL
        fee_pct = (self.fees["taker_pct"] + self.fees["slippage_pct"]) / 100
        stake = trade["stake_usd"]
        exit_fee = stake * fee_pct
        total_fees = trade["entry_fee"] + exit_fee

        if trade["side"] == "LONG":
            pnl_pct = (exit_price - trade["entry_price"]) / trade["entry_price"]
        else:
            pnl_pct = (trade["entry_price"] - exit_price) / trade["entry_price"]

        pnl_usd = stake * pnl_pct - total_fees

        now = datetime.now(UTC)

        if not self.paper_mode and self._exchange:
            try:
                side = "sell" if trade["side"] == "LONG" else "buy"
                await self._exchange.create_market_order(
                    symbol, side, trade["quantity"],
                    params={"reduceOnly": True},
                )
            except Exception as e:
                log.error("Failed to close %s %s: %s", trade["side"], symbol, e)
                return None

        # Update DB
        await db.execute(
            """
            UPDATE trades SET
                exit_time = %s, exit_price = %s,
                pnl_usd = %s, pnl_pct = %s, fees_usd = %s,
                exit_reason = %s
            WHERE id = %s
            """,
            (now, exit_price, pnl_usd, round(pnl_pct * 100, 4),
             total_fees, reason, trade["id"]),
        )

        log.info("CLOSED %s %s @ %.4f reason=%s PnL=$%.2f (%.2f%%) fees=$%.2f [%s]",
                 trade["side"], symbol, exit_price, reason,
                 pnl_usd, pnl_pct * 100, total_fees,
                 "PAPER" if trade.get("is_paper", True) else "LIVE")

        trade.update({
            "exit_time": now,
            "exit_price": exit_price,
            "pnl_usd": pnl_usd,
            "pnl_pct": pnl_pct * 100,
            "fees_usd": total_fees,
            "exit_reason": reason,
        })

        # Telegram alert
        if self._notifier:
            try:
                await self._notifier.notify_trade_closed(trade)
            except Exception as e:
                log.warning("Telegram notify_trade_closed failed: %s", e)

        return trade

    async def get_open_trades(self) -> list[dict]:
        """Get all currently open trades from DB."""
        import json
        rows = await db.fetch_all(
            """
            SELECT id, signal_id, symbol, side, entry_time, entry_price,
                   quantity, stop_loss, take_profit, is_paper, metadata
            FROM trades
            WHERE exit_time IS NULL
            ORDER BY entry_time
            """
        )
        # Add computed fields. Leemos stake_usd del metadata (guardado al abrir),
        # no lo recomputamos como entry_price*quantity.
        #
        # CUIDADO con el fallback (29/05/2026): si metadata no tiene stake_usd
        # (caso pre-refactor leverage del 27/05/2026), caemos a
        # `entry_price * quantity` que es el NOTIONAL, no el stake. En 1x sin
        # leverage notional == stake, pero si en el futuro se introdujera
        # leverage, este fallback subreporta el stake. Hoy es seguro porque
        # todos los trades nuevos guardan stake_usd y el bot no usa leverage,
        # pero logueamos cuando se cae al fallback para detectar trades viejos.
        fee_pct = (self.fees["taker_pct"] + self.fees["slippage_pct"]) / 100
        for r in rows:
            meta = r.get("metadata") or {}
            if isinstance(meta, str):
                meta = json.loads(meta)
            if "stake_usd" in meta:
                r["stake_usd"] = meta["stake_usd"]
            else:
                log.warning(
                    "Trade id=%s sin stake_usd en metadata, usando notional=entry*qty como fallback",
                    r.get("id"),
                )
                r["stake_usd"] = r["entry_price"] * r["quantity"]
            r["entry_fee"] = r["stake_usd"] * fee_pct
        return rows

    async def check_exits(self, open_trades: list[dict], max_hold_hours: float = 48.0,
                          min_hold_hours: float = 0.0) -> list[dict]:
        """
        Check SL/TP/time exits for all open positions.

        Returns list of trades that were closed this cycle.
        """
        now = datetime.now(UTC)
        closed = []

        for trade in open_trades:
            price = await self.get_current_price(trade["symbol"])
            if price is None:
                continue

            # Persist live price for Grafana (updated every exit cycle ~2min)
            await db.execute(
                """INSERT INTO live_prices (symbol, price, updated_at)
                   VALUES (%s, %s, NOW())
                   ON CONFLICT (symbol) DO UPDATE SET price = EXCLUDED.price, updated_at = NOW()""",
                (trade["symbol"], price),
            )

            hold_hours = (now - trade["entry_time"]).total_seconds() / 3600

            # Check stop loss — use SL price as fill (simulates exchange stop order)
            if trade["side"] == "LONG" and price <= trade["stop_loss"]:
                result = await self.close_position(trade, "stop_loss", trade["stop_loss"])
                if result:
                    closed.append(result)
                continue
            if trade["side"] == "SHORT" and price >= trade["stop_loss"]:
                result = await self.close_position(trade, "stop_loss", trade["stop_loss"])
                if result:
                    closed.append(result)
                continue

            # Check take profit — use TP price as fill (simulates exchange limit order)
            # Only if min hold time has passed
            if hold_hours >= min_hold_hours:
                if trade["side"] == "LONG" and price >= trade["take_profit"]:
                    result = await self.close_position(trade, "take_profit", trade["take_profit"])
                    if result:
                        closed.append(result)
                    continue
                if trade["side"] == "SHORT" and price <= trade["take_profit"]:
                    result = await self.close_position(trade, "take_profit", trade["take_profit"])
                    if result:
                        closed.append(result)
                    continue

            # Check max hold time
            if hold_hours >= max_hold_hours:
                result = await self.close_position(trade, "time_exit", price)
                if result:
                    closed.append(result)
                continue

        return closed

    async def _store_trade_open(self, trade: dict) -> int:
        """Insert new trade into DB, return trade ID."""
        import json
        row = await db.fetch_one(
            """
            INSERT INTO trades (signal_id, symbol, side, entry_time, entry_price,
                                quantity, stop_loss, take_profit,
                                is_paper, metadata)
            VALUES (%s, %s, %s, %s, %s, %s, %s, %s, %s, %s)
            RETURNING id
            """,
            (
                trade.get("signal_id"),
                trade["symbol"],
                trade["side"],
                trade["entry_time"],
                trade["entry_price"],
                trade["quantity"],
                trade["stop_loss"],
                trade["take_profit"],
                trade.get("is_paper", True),
                json.dumps({"stake_usd": trade["stake_usd"]}),
            ),
        )
        # Un INSERT ... RETURNING siempre trae una fila, salvo que la conexión
        # se haya caído — y ahí `fetch_one` devuelve None y esto reventaba con
        # "NoneType is not subscriptable" a veinte líneas del problema real.
        # `fetch_required` falla en el lugar y con el motivo. Es la razón por la
        # que existe (ver CLAUDE.md > Infraestructura de calidad).
        if row is None:
            raise RuntimeError(
                "El INSERT del trade no devolvió id: ¿se cayó la conexión? "
                "El trade PUEDE haberse guardado; revisar antes de reintentar.")
        return row["id"]
