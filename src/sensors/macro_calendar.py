"""
Sensor B: Macro calendar.

Lee el feed RSS de ForexFactory (gratis) que lista eventos economicos US y avisa
por Telegram el dia anterior cuando hay un evento de alto impacto (PPI, CPI, FOMC, NFP).

NO toma decisiones. Solo informa que puede haber lluvia el dia siguiente.

Por que ForexFactory: es el calendario macro mas usado, gratis, RSS abierto. Los
eventos US "high impact" son los que mueven crypto via risk-on/risk-off.

Falla silenciosa: si el feed RSS no responde, no rompemos el bot. Solo log warning.
"""

import logging
import re
from datetime import datetime, timedelta, timezone, UTC

log = logging.getLogger("alpha_bot.sensors.calendar")

CALENDAR_URL = "https://nfs.faireconomy.media/ff_calendar_thisweek.xml"

# Eventos que nos interesan (alto impacto, US). Match case-insensitive sobre el titulo.
HIGH_IMPACT_KEYWORDS = [
    "ppi", "cpi", "fomc", "fed funds rate", "non-farm payroll",
    "nfp", "interest rate decision", "powell",
]

# Solo alertar para eventos en las proximas N horas
LOOKAHEAD_HOURS = 24
CHECK_INTERVAL_HOURS = 6  # cuanto esperar entre chequeos


def parse_rss_events(xml_text: str) -> list[dict]:
    """
    Funcion pura: extrae eventos de un XML RSS de ForexFactory.

    Formato esperado (simplificado):
        <event>
          <title>USD CPI m/m</title>
          <country>USD</country>
          <date>May 13, 2026</date>
          <time>8:30am</time>
          <impact>High</impact>
        </event>

    Args:
        xml_text: contenido del feed RSS como string

    Returns:
        Lista de dicts con {title, country, datetime_utc, impact}
    """
    events = []
    # Parser ingenuo (sin dependencias extras): regex sobre el XML simple de FF
    item_pattern = re.compile(r"<event>(.*?)</event>", re.DOTALL | re.IGNORECASE)
    field_pattern = re.compile(r"<(\w+)>(.*?)</\1>", re.DOTALL)

    for match in item_pattern.finditer(xml_text):
        fields = dict(field_pattern.findall(match.group(1)))
        title = fields.get("title", "").strip()
        country = fields.get("country", "").strip().upper()
        date_str = fields.get("date", "").strip()
        time_str = fields.get("time", "").strip()
        impact = fields.get("impact", "").strip().lower()

        if not title or not date_str:
            continue

        # Parse "May 13, 2026" + "8:30am" -> datetime
        try:
            dt_str = f"{date_str} {time_str}".strip()
            # Intentar varios formatos
            event_dt = None
            for fmt in ("%b %d, %Y %I:%M%p", "%b %d, %Y %I:%M %p", "%b %d, %Y"):
                try:
                    event_dt = datetime.strptime(dt_str, fmt)
                    break
                except ValueError:
                    continue
            if event_dt is None:
                continue
            # FF publica en EST/EDT — detectamos DST con zoneinfo. Antes (29/05/2026)
            # hardcodeabamos UTC-4 (EDT), lo que daba 1h de error en eventos de invierno
            # (noviembre-marzo). Ahora delegamos a la libreria estandar.
            try:
                from zoneinfo import ZoneInfo
                event_dt_utc = event_dt.replace(tzinfo=ZoneInfo("America/New_York")).astimezone(UTC)
            except Exception:
                # Fallback: UTC-4 (EDT). Solo aplica si zoneinfo no esta disponible
                # (Python <3.9 o falta tzdata en Windows). Mantiene compat.
                event_dt_utc = event_dt.replace(tzinfo=timezone(timedelta(hours=-4))).astimezone(UTC)
        except Exception as e:
            log.debug("Skipping calendar item (parse error): %s", e)
            continue

        events.append({
            "title": title,
            "country": country,
            "datetime_utc": event_dt_utc,
            "impact": impact,
        })

    return events


def filter_relevant(events: list[dict]) -> list[dict]:
    """
    Funcion pura: filtra eventos de alto impacto US en las proximas LOOKAHEAD_HOURS.
    """
    now = datetime.now(UTC)
    cutoff = now + timedelta(hours=LOOKAHEAD_HOURS)
    relevant = []

    for ev in events:
        if ev["country"] != "USD":
            continue
        if ev["impact"] != "high":
            continue
        if not (now < ev["datetime_utc"] <= cutoff):
            continue
        title_lower = ev["title"].lower()
        if not any(kw in title_lower for kw in HIGH_IMPACT_KEYWORDS):
            continue
        relevant.append(ev)

    return relevant


class MacroCalendar:
    """Lee el RSS de ForexFactory periodicamente y alerta antes de eventos importantes."""

    def __init__(self, notifier=None):
        self.notifier = notifier
        # Eventos ya alertados (set de "titulo|fecha_isoformat") para no duplicar
        self._alerted: set[str] = set()
        self._last_check_at: datetime | None = None

    def _event_key(self, event: dict) -> str:
        return f"{event['title']}|{event['datetime_utc'].isoformat()}"

    async def evaluate(self) -> None:
        """Lee el feed (cooldown CHECK_INTERVAL_HOURS) y alerta eventos proximos.

        Implementa retry con backoff exponencial (3 intentos: 0s, 2s, 8s) para
        que un fallo transitorio del RSS no haga perder el alerta del dia. Solo
        despues de los 3 intentos se considera fallo definitivo y se loguea
        como error (no warning) para que sea visible.
        """
        now = datetime.now(UTC)
        if self._last_check_at and now - self._last_check_at < timedelta(hours=CHECK_INTERVAL_HOURS):
            return

        import aiohttp
        import asyncio
        timeout = aiohttp.ClientTimeout(total=15)
        backoff_seconds = [0, 2, 8]
        xml_text: str | None = None
        last_error: str | None = None

        for attempt, wait_s in enumerate(backoff_seconds, start=1):
            if wait_s:
                await asyncio.sleep(wait_s)
            try:
                async with aiohttp.ClientSession(timeout=timeout) as session:
                    async with session.get(CALENDAR_URL) as resp:
                        if resp.status != 200:
                            last_error = f"status {resp.status}"
                            log.warning(
                                "Macro calendar fetch attempt %d/%d failed: %s",
                                attempt, len(backoff_seconds), last_error,
                            )
                            continue
                        xml_text = await resp.text()
                        break
            except Exception as e:
                last_error = str(e)
                log.warning(
                    "Macro calendar fetch attempt %d/%d error: %s",
                    attempt, len(backoff_seconds), last_error,
                )

        if xml_text is None:
            # Los 3 intentos fallaron — esto SI es serio (perdemos la alerta
            # del dia). Subimos a log.error para que sea visible en monitoreo.
            log.error(
                "Macro calendar fetch failed after %d attempts. Last error: %s. "
                "Today's macro alert will not be sent.",
                len(backoff_seconds), last_error,
            )
            return

        self._last_check_at = now
        events = parse_rss_events(xml_text)
        relevant = filter_relevant(events)

        # Housekeeping del set _alerted: eliminar entries cuyo evento ya
        # paso hace mas de 7 dias. Antes el housekeeping solo limpiaba si el
        # evento volvia a aparecer en `relevant`, pero eventos viejos no vuelven
        # a aparecer en el RSS — el set crecia sin limite. Con 365 eventos/ano,
        # despues de un año son 365 entries muertos.
        #
        # Formato de la key: "titulo|fecha-iso". Parseamos la fecha y filtramos.
        cutoff = now - timedelta(days=7)
        cleaned = set()
        for key in self._alerted:
            try:
                # Tomamos el ultimo "|" por si el titulo contiene "|"
                ts_str = key.rsplit("|", 1)[1]
                event_dt = datetime.fromisoformat(ts_str)
                if event_dt > cutoff:
                    cleaned.add(key)
            except (ValueError, IndexError):
                # Key con formato raro — la dejamos por las dudas, no es lo
                # comun. El siguiente cleanup la sacara si nunca mas aparece.
                cleaned.add(key)
        self._alerted = cleaned

        for ev in relevant:
            key = self._event_key(ev)
            if key in self._alerted:
                continue
            if not self.notifier:
                continue
            hours_until = (ev["datetime_utc"] - now).total_seconds() / 3600
            try:
                await self.notifier.notify_macro_event(
                    title=ev["title"],
                    when_utc=ev["datetime_utc"],
                    hours_until=hours_until,
                )
                self._alerted.add(key)
            except Exception as e:
                log.error("Failed to send macro calendar alert: %s", e)
