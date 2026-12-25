"""
Adapter live de senales de funding rate: lee de la DB de Postgres y delega a core.

Disenado para ser un wrapper delgado: toda la logica matematica vive en core.py.
Este archivo solo se preocupa por buscar los datos en la DB, llamar a core, y
empaquetar el resultado en objetos Signal/rankings que el resto del bot consume.
"""

from __future__ import annotations

import logging
from datetime import datetime, UTC

import numpy as np

from src import db
from src.signals.base import Direction, Signal
from src.signals.funding_rate import core

log = logging.getLogger("alpha_bot.signals.funding_rate")


async def compute_funding_signals(
    symbols: list[str] | None = None,
    lookback_readings: int = 3,
    percentile_long: float = 10.0,
    percentile_short: float = 90.0,
) -> tuple[list[Signal], list[dict]]:
    """
    Genera senales de funding rate para los pares monitoreados.

    Devuelve (signals, rankings):
      - signals: lista de Signal solo para pares con cumulative en zona extrema.
      - rankings: lista de dicts para TODOS los pares (incluso sin senal).
        Sirve para el panel de Grafana "competencia por slots".
    """
    if symbols is None:
        rows = await db.fetch_all(
            "SELECT symbol FROM monitored_pairs WHERE is_active = TRUE"
        )
        symbols = [r["symbol"] for r in rows]

    # Paso 1: traer rates por simbolo y calcular cumulative rolling
    cumulative_per_symbol = await _load_cumulative(symbols, lookback_readings)
    if not cumulative_per_symbol:
        log.warning("No funding data available for signal computation")
        return [], []

    # Paso 2: pool global para calcular percentiles (P_long, P_short)
    all_cum = np.concatenate([np.asarray(v) for v in cumulative_per_symbol.values()])
    if len(all_cum) == 0:
        return [], []
    sorted_pool = np.sort(all_cum)
    p_long, p_short = core.percentiles_from_pool(all_cum, percentile_long, percentile_short)

    log.debug(
        "Funding percentiles: P%.0f=%.6f, P%.0f=%.6f (n=%d values)",
        percentile_long, p_long, percentile_short, p_short, len(all_cum),
    )

    # Paso 3: para cada par, evaluar el cumulative actual y empaquetar resultado
    signals: list[Signal] = []
    rankings: list[dict] = []
    now = datetime.now(UTC)

    for symbol, cum_values in cumulative_per_symbol.items():
        if len(cum_values) == 0:
            continue
        current_cum = float(cum_values[-1])
        global_pct = core.global_percentile_of(current_cum, sorted_pool)
        direction, strength, strength_pct = core.classify_signal(
            current_cum, global_pct, p_long, p_short,
            percentile_long, percentile_short,
        )

        ranking = {
            "symbol": symbol,
            "timestamp": now,
            "cumulative_funding": current_cum,
            "global_percentile": global_pct,
            "direction": direction,
            "strength": strength,
            "strength_pct": strength_pct,
            "has_signal": direction is not None,
        }
        rankings.append(ranking)

        if direction is None:
            continue

        signals.append(Signal(
            symbol=symbol,
            timestamp=now,
            signal_type="funding_rate",
            direction=Direction[direction],
            strength=strength,
            metadata={
                "cumulative_funding": current_cum,
                "percentile_threshold": p_long if direction == "LONG" else p_short,
                "lookback_readings": lookback_readings,
                "global_percentile": global_pct,
                "strength_pct": strength_pct,
            },
        ))
        log.info(
            "%s signal: %s cum_funding=%.6f (%s P%.0f) strength=%.2f (%.0f%% del maximo)",
            direction, symbol, current_cum,
            "below" if direction == "LONG" else "above",
            percentile_long if direction == "LONG" else percentile_short,
            strength, strength_pct * 100,
        )

    log.info(
        "Funding signals: %d generated from %d pairs checked",
        len(signals), len(symbols),
    )
    return signals, rankings


async def _load_cumulative(symbols: list[str],
                           lookback_readings: int) -> dict[str, list[float]]:
    """
    Lee funding_rates de la DB y devuelve cumulative rolling por simbolo.

    Una sola query batch con `ANY(%s)` en vez de N queries individuales.
    Antes hacia 1 query por simbolo (N+1 pattern) — con 8 pares eran 8
    round-trips a Postgres en cada signal cycle. Ahora es 1 round-trip y
    se agrupa en Python.
    """
    if not symbols:
        return {}

    rows = await db.fetch_all(
        "SELECT symbol, timestamp, rate FROM funding_rates "
        "WHERE symbol = ANY(%s) ORDER BY symbol, timestamp ASC",
        (symbols,),
    )

    # Agrupar rates por simbolo manteniendo el orden temporal (ya viene ordenado).
    by_symbol: dict[str, tuple[list, list[float]]] = {}
    for r in rows:
        ts_list, rate_list = by_symbol.setdefault(r["symbol"], ([], []))
        ts_list.append(r["timestamp"])
        rate_list.append(r["rate"])

    result: dict[str, list[float]] = {}
    for symbol, (ts_list, rates) in by_symbol.items():
        if len(rates) < lookback_readings:
            continue
        result[symbol] = core.rolling_cumulative(
            rates, lookback_readings, timestamps=ts_list, symbol=symbol
        ).tolist()
    return result
