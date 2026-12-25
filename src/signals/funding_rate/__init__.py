"""
Senales de funding rate (mean reversion).

Estructura del paquete:
- core.py: funciones puras (rolling cumulative, strength, classify).
- live.py: adapter async que lee de la DB (lo usa src/main.py).
- backtest.py: adapter sincronico sobre DataFrame (lo usa run_backtest y sweep).

Hacemos lazy import del modulo backtest (29/05/2026) para que el bot vivo en VPS
NO cargue pandas (~80MB de RAM). El bot vivo solo usa `compute_funding_signals`
de live.py. Los modulos de backtest solo se cargan cuando se piden explicitamente,
lo cual pasa en sweep, backtest_single, monte_carlo — todos local, no VPS.
"""

from src.signals.funding_rate.live import compute_funding_signals


def __getattr__(name: str):
    """Lazy import: solo carga backtest.py (y pandas) cuando se accede."""
    if name in ("compute_funding_signals_backtest",
                "fit_funding_thresholds",
                "classify_signals_in_window"):
        from src.signals.funding_rate import backtest as _bt
        return getattr(_bt, name)
    raise AttributeError(f"module {__name__!r} has no attribute {name!r}")


__all__ = [
    "compute_funding_signals",
    "compute_funding_signals_backtest",
    "fit_funding_thresholds",
    "classify_signals_in_window",
]
