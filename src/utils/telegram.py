"""
Telegram Alert System.

Sends notifications when the bot opens/closes trades,
hits circuit breakers, or encounters errors.

Uses Telegram Bot API directly (no extra dependencies).
Configure in config.yaml:
    telegram:
      enabled: true
      bot_token: "123456:ABC..."
      chat_id: "123456789"
"""

import logging

import aiohttp

log = logging.getLogger("alpha_bot.telegram")

_BASE_URL = "https://api.telegram.org/bot{token}/sendMessage"


def _scrub(text: str, *secrets: str) -> str:
    """Replace any secret substrings with '***' before logging."""
    for s in secrets:
        if s:
            text = text.replace(s, "***")
    return text


class TelegramNotifier:
    """Sends trade alerts via Telegram."""

    def __init__(self, bot_token: str, chat_id: str):
        self.bot_token = bot_token
        self.chat_id = chat_id
        self._url = _BASE_URL.format(token=bot_token)
        # Se abre en `init()` (crear la sesion es async). Anotado explicito para
        # que asignarle un ClientSession despues no aparezca como error de tipo.
        self._session: aiohttp.ClientSession | None = None
    async def init(self, announce: bool = True):
        """Initialize HTTP session. Con announce=True avisa el arranque del BOT.

        announce=False es para scripts efimeros (healthcheck, status) que solo
        necesitan mandar UN mensaje propio: hasta el 10/06/2026 cada alerta del
        healthcheck venia precedida de un 'Alpha Bot INICIADO' y seguida de un
        'Alpha Bot DETENIDO' espurios — parecia que el bot real se reiniciaba.
        """
        self._session = aiohttp.ClientSession()
        if not announce:
            return
        ok = await self._send(
            "🟢 <b>Alpha Bot INICIADO</b>\n\n"
            "Bot conectado y operando.\n"
            "Modo: monitoreo + trading automático."
        )
        if ok:
            log.info("Telegram notifications enabled (chat_id=%s)", self.chat_id)
        else:
            log.error("Telegram test message failed — check token and chat_id")

    async def close(self, announce: bool = True):
        """Close HTTP session. Con announce=True avisa la parada del BOT."""
        if self._session:
            if announce:
                await self._send(
                    "🔴 <b>Alpha Bot DETENIDO</b>\n\n"
                    "Bot desconectado. No se monitorean posiciones."
                )
            await self._session.close()
            self._session = None

    async def send_message(self, text: str, parse_mode: str = "HTML") -> bool:
        """
        API publica para mandar un mensaje arbitrario.

        Usado por scripts externos (healthcheck, status) que necesitan enviar
        alertas custom no cubiertas por los notify_* especificos. Devuelve True
        si el envio fue exitoso.

        Delega en _send (logica de bajo nivel + scrubbing de credenciales en
        logs de error).
        """
        return await self._send(text, parse_mode=parse_mode)

    async def _send(self, text: str, parse_mode: str = "HTML") -> bool:
        """Send a message. Returns True if successful."""
        if not self._session:
            return False
        try:
            payload = {
                "chat_id": self.chat_id,
                "text": text,
                "parse_mode": parse_mode,
            }
            async with self._session.post(self._url, json=payload) as resp:
                if resp.status == 200:
                    return True
                else:
                    body = await resp.text()
                    # Scrub bot_token and chat_id from body before logging — Telegram
                    # error responses can echo back the URL or payload in some cases.
                    log.error(
                        "Telegram API error %d: %s",
                        resp.status,
                        _scrub(body, self.bot_token, self.chat_id)[:500],
                    )
                    return False
        except Exception as e:
            log.error("Telegram send error: %s", _scrub(str(e), self.bot_token, self.chat_id))
            return False

    # --- Trade alerts -------------------------------------------------------

    async def notify_trade_opened(self, trade: dict):
        """Alert when a new trade is opened."""
        symbol = trade["symbol"].replace("/USDT:USDT", "")
        direction = trade["side"]
        price = trade["entry_price"]
        stake = trade.get("stake_usd", 0)
        sl = trade.get("stop_loss", 0)
        tp = trade.get("take_profit", 0)
        mode = "PAPER" if trade.get("is_paper", True) else "LIVE"

        arrow = "🟢 LONG" if direction == "LONG" else "🔴 SHORT"

        msg = (
            f"<b>{arrow} — {symbol}</b>\n"
            f"\n"
            f"Precio entrada: <code>{price:.4f}</code>\n"
            f"Stake: <code>${stake:.2f}</code>\n"
            f"Stop Loss: <code>{sl:.4f}</code>\n"
            f"Take Profit: <code>{tp:.4f}</code>\n"
            f"\n"
            f"Modo: <b>{mode}</b>"
        )
        await self._send(msg)

    async def notify_trade_closed(self, trade: dict):
        """Alert when a trade is closed."""
        symbol = trade["symbol"].replace("/USDT:USDT", "")
        direction = trade["side"]
        entry = trade["entry_price"]
        exit_p = trade.get("exit_price", 0)
        pnl = trade.get("pnl_usd", 0)
        pnl_pct = trade.get("pnl_pct", 0)
        reason = trade.get("exit_reason", "unknown")
        fees = trade.get("fees_usd", 0)
        mode = "PAPER" if trade.get("is_paper", True) else "LIVE"

        # Result emoji
        if pnl > 0:
            result = "✅ GANANCIA"
        else:
            result = "❌ PÉRDIDA"

        # Reason in Spanish
        reason_map = {
            "stop_loss": "Stop Loss",
            "take_profit": "Take Profit",
            "time_exit": "Tiempo máximo",
            "manual": "Manual",
        }
        reason_str = reason_map.get(reason, reason)

        msg = (
            f"<b>{result} — {symbol} ({direction})</b>\n"
            f"\n"
            f"Entrada: <code>{entry:.4f}</code>\n"
            f"Salida: <code>{exit_p:.4f}</code>\n"
            f"Motivo: <b>{reason_str}</b>\n"
            f"\n"
            f"PnL: <code>${pnl:+.2f}</code> (<code>{pnl_pct:+.2f}%</code>)\n"
            f"Fees: <code>${fees:.2f}</code>\n"
            f"\n"
            f"Modo: <b>{mode}</b>"
        )
        await self._send(msg)

    async def notify_circuit_breaker(self, reason: str, cooldown_hours: float):
        """Alert when circuit breaker triggers."""
        msg = (
            f"⚠️ <b>CIRCUIT BREAKER ACTIVADO</b>\n"
            f"\n"
            f"Motivo: {reason}\n"
            f"Trading pausado por {cooldown_hours:.0f} horas.\n"
            f"\n"
            f"El bot sigue monitoreando pero no abrirá trades nuevos."
        )
        await self._send(msg)

    async def notify_error(self, error_msg: str):
        """Alert on critical errors."""
        msg = (
            f"🚨 <b>ERROR</b>\n"
            f"\n"
            f"<code>{error_msg[:500]}</code>"
        )
        await self._send(msg)

    async def notify_bot_stopped(self, reason: str = ""):
        """Alert that the bot is shutting down."""
        msg = (
            f"🛑 <b>Alpha Bot DETENIDO</b>\n"
            f"\n"
            f"{reason}" if reason else "🛑 <b>Alpha Bot DETENIDO</b>"
        )
        await self._send(msg)

    async def notify_pair_frozen(self, symbol: str, consecutive_sl: int):
        """Alert that a pair was frozen after too many consecutive SL."""
        pair = symbol.replace("/USDT:USDT", "").replace("/USDT", "")
        msg = (
            f"🧊 <b>{pair} FREEZEADO</b>\n"
            f"\n"
            f"{consecutive_sl} SL consecutivos sin rebote.\n"
            f"El par entra en modo observación por al menos 24h.\n"
            f"No se abrirán nuevas posiciones en {pair} hasta que el precio recupere, "
            f"el funding vuelva a zona neutral y el volumen sea suficiente."
        )
        await self._send(msg)

    async def notify_pair_unfrozen(self, symbol: str, price: float, funding_pct: float):
        """Alert that a frozen pair was auto-released."""
        pair = symbol.replace("/USDT:USDT", "").replace("/USDT", "")
        msg = (
            f"✅ <b>{pair} DESCONGELADO</b>\n"
            f"\n"
            f"Condiciones normalizadas:\n"
            f"Precio actual: <code>${price:.4f}</code>\n"
            f"Funding percentil: <code>P{funding_pct:.1f}</code>\n"
            f"El par vuelve a estar disponible para trading."
        )
        await self._send(msg)

    async def notify_pair_still_frozen(self, symbol: str, hours: float,
                                       price: float, price_at_freeze: float,
                                       funding_pct: float, volume_ok: bool):
        """Alert that a pair is still frozen after 48h — needs manual review."""
        pair = symbol.replace("/USDT:USDT", "").replace("/USDT", "")
        pct_change = ((price - price_at_freeze) / price_at_freeze * 100) if price_at_freeze else 0
        funding_str = f"P{funding_pct:.1f}" if funding_pct is not None else "N/A"
        msg = (
            f"⚠️ <b>{pair} — REVISAR MANUALMENTE</b>\n"
            f"\n"
            f"Lleva {hours:.0f}h freezeado y no se normalizó.\n"
            f"Precio al freeze: <code>${price_at_freeze:.4f}</code>\n"
            f"Precio actual: <code>${price:.4f}</code> ({pct_change:+.1f}%)\n"
            f"Funding percentil: <code>{funding_str}</code>\n"
            f"Volumen suficiente: <code>{'Sí' if volume_ok else 'No'}</code>\n"
            f"Decidir: ¿sacar de whitelist o dejar observando?"
        )
        await self._send(msg)

    async def notify_macro_skew(self, state: str, avg_percentile: float,
                                n_pairs: int, n_extreme_low: int, n_extreme_high: int):
        """
        Sensor A: el promedio de percentiles de la whitelist esta unidireccional.

        state: "low" (todos para LONG), "high" (todos para SHORT), o "neutral" (vuelta al centro)
        """
        if state == "low":
            msg = (
                f"☔ <b>MACRO: mercado cargado para LONG</b>\n"
                f"\n"
                f"Promedio percentil whitelist: <code>{avg_percentile:.1f}</code> (umbral 25)\n"
                f"Pares con funding extremo (P&lt;15): <code>{n_extreme_low}/{n_pairs}</code>\n"
                f"\n"
                f"Posible regimen risk-off: muchos shorts a la vez en la whitelist.\n"
                f"El bot va a entrar LONG repetidamente. Si el macro persiste, esperar SL "
                f"hasta que reviertan. No tocar el bot."
            )
        elif state == "high":
            msg = (
                f"🌞 <b>MACRO: mercado cargado para SHORT</b>\n"
                f"\n"
                f"Promedio percentil whitelist: <code>{avg_percentile:.1f}</code> (umbral 75)\n"
                f"Pares con funding extremo (P&gt;85): <code>{n_extreme_high}/{n_pairs}</code>\n"
                f"\n"
                f"Posible regimen euforico: muchos longs apalancados.\n"
                f"El bot va a entrar SHORT repetidamente. Misma logica que el caso opuesto."
            )
        else:
            msg = (
                f"☁️ <b>MACRO: vuelta a zona neutral</b>\n"
                f"\n"
                f"Promedio percentil whitelist: <code>{avg_percentile:.1f}</code>\n"
                f"El mercado dejo de estar unidireccional. Operacion normal."
            )
        await self._send(msg)

    async def notify_btc_regime_change(self, old_regime: str, new_regime: str,
                                       current_price: float, sma: float,
                                       distance_pct: float):
        """Sensor C: BTC cruzo la SMA-200 (cambio de regimen estructural)."""
        emoji = "🐂" if new_regime == "bull" else "🐻"
        msg = (
            f"{emoji} <b>BTC: cambio de regimen</b>\n"
            f"\n"
            f"<code>{old_regime.upper()} → {new_regime.upper()}</code>\n"
            f"Precio: <code>${current_price:,.0f}</code>\n"
            f"SMA-200: <code>${sma:,.0f}</code> ({distance_pct:+.1f}%)\n"
            f"\n"
            f"Los pares de la whitelist estan validados en ambos regimenes, "
            f"pero los parametros pueden comportarse distinto. Vigilar PF en las "
            f"proximas semanas. Si cambia mucho, considerar re-correr el sweep."
        )
        await self._send(msg)

    async def notify_macro_event(self, title: str, when_utc, hours_until: float):
        """Sensor B: evento economico de alto impacto en proximas 24h."""
        when_str = when_utc.strftime("%Y-%m-%d %H:%M UTC")
        msg = (
            f"📅 <b>Evento macro proximo</b>\n"
            f"\n"
            f"<code>{title}</code>\n"
            f"Cuando: {when_str} (en {hours_until:.0f}h)\n"
            f"\n"
            f"Los eventos high-impact de USD (PPI, CPI, FOMC) suelen mover crypto "
            f"via risk-on/risk-off. Si el bot tiene rachas malas las proximas horas, "
            f"el contexto explica."
        )
        await self._send(msg)

    async def notify_daily_summary(self, summary: dict):
        """Daily performance summary."""
        pnl = summary.get("daily_pnl", 0)
        pf = summary.get("profit_factor")
        pf_str = f"{pf:.2f}" if pf is not None else "N/A"
        trades = summary.get("trades_today", 0)
        wins = summary.get("wins_today", 0)
        losses = trades - wins
        msg = (
            f"📊 <b>Resumen del día</b>\n"
            f"\n"
            f"Equity: <code>${summary.get('equity', 0):.2f}</code>\n"
            f"PnL: <code>${pnl:+.2f}</code>\n"
            f"Trades: <code>{trades}</code> ({wins}W / {losses}L — "
            f"{summary.get('win_rate', 0):.0f}% win rate)\n"
            f"Profit Factor: <code>{pf_str}</code>\n"
            f"Posiciones abiertas: <code>{summary.get('open_positions', 0)}</code>\n"
            f"Drawdown: <code>{summary.get('drawdown_pct', 0):.1f}%</code>"
        )
        await self._send(msg)
