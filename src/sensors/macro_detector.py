"""
Sensor A: Macro detector.

Mira el promedio del percentil global de funding de la whitelist. Si el promedio
cae < 25 (todos cargados para LONG, mercado en panico) o sube > 75 (todos para
SHORT, mercado eufórico), avisa por Telegram que el mercado esta unidireccional.

Esto NO toma decisiones. Solo informa.

Por que existe: durante una racha mala (caso CRV/AAVE mayo 2026), saber que es
macro y no bug evita que el dueno del bot intervenga en panico. Los datos del
backtest mostraron que el 80-95% de las rachas largas terminan con WIN.
"""

import logging
from datetime import datetime, timedelta, UTC

log = logging.getLogger("alpha_bot.sensors.macro")

# Threshold: promedio de percentiles < esto -> mercado cargado para LONG
LOW_THRESHOLD = 25.0
# Threshold: promedio > esto -> mercado cargado para SHORT
HIGH_THRESHOLD = 75.0
# No re-alertar mas de una vez cada N horas mientras la condicion siga
COOLDOWN_HOURS = 12


def compute_market_skew(rankings: list[dict]) -> dict | None:
    """
    Funcion pura: dado el ranking de signal_rankings de la whitelist, calcula
    el promedio de global_percentile y la dispersion.

    Args:
        rankings: lista de dicts con clave "global_percentile" (0-100)

    Returns:
        dict con avg_percentile, n_pairs, n_extreme_low, n_extreme_high
        o None si no hay datos suficientes.
    """
    valid = [r for r in rankings if r.get("global_percentile") is not None]
    if len(valid) < 3:
        return None

    percentiles = [float(r["global_percentile"]) for r in valid]
    avg = sum(percentiles) / len(percentiles)
    n_low = sum(1 for p in percentiles if p < 15)
    n_high = sum(1 for p in percentiles if p > 85)

    return {
        "avg_percentile": avg,
        "n_pairs": len(percentiles),
        "n_extreme_low": n_low,
        "n_extreme_high": n_high,
    }


class MacroDetector:
    """Estado en memoria: ultimo estado alertado y cuando, para evitar spam."""

    def __init__(self, notifier=None):
        self.notifier = notifier
        # Estado actual: "neutral" | "low" | "high"
        self._current_state = "neutral"
        self._last_alert_at: datetime | None = None

    def _classify(self, avg: float) -> str:
        if avg < LOW_THRESHOLD:
            return "low"
        if avg > HIGH_THRESHOLD:
            return "high"
        return "neutral"

    async def evaluate(self, rankings: list[dict]) -> None:
        """Evaluar el estado actual y notificar si cambio."""
        skew = compute_market_skew(rankings)
        if skew is None:
            return

        new_state = self._classify(skew["avg_percentile"])
        now = datetime.now(UTC)

        # Cambio neutral -> extremo: siempre alerta
        # Mismo estado extremo: respeta cooldown
        # Vuelta a neutral: alerta una vez
        should_alert = False
        if new_state != self._current_state:
            if new_state == "neutral":
                # Salimos del extremo, avisar
                should_alert = True
            elif self._current_state == "neutral":
                # Entramos a extremo, avisar
                should_alert = True
            else:
                # Pasamos de low a high directamente (raro): avisar
                should_alert = True
        elif new_state != "neutral" and self._last_alert_at:
            # Mismo estado extremo, respetar cooldown
            if now - self._last_alert_at > timedelta(hours=COOLDOWN_HOURS):
                should_alert = True

        if should_alert and self.notifier:
            try:
                await self.notifier.notify_macro_skew(
                    state=new_state,
                    avg_percentile=skew["avg_percentile"],
                    n_pairs=skew["n_pairs"],
                    n_extreme_low=skew["n_extreme_low"],
                    n_extreme_high=skew["n_extreme_high"],
                )
                self._last_alert_at = now
            except Exception as e:
                log.error("Failed to send macro skew alert: %s", e)

        if new_state != self._current_state:
            log.info(
                "Macro skew changed: %s -> %s (avg=%.1f)",
                self._current_state, new_state, skew["avg_percentile"],
            )
            self._current_state = new_state
