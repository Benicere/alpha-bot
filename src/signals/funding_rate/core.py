"""
Calculo puro de senales de funding rate (sin I/O).

Este modulo contiene la logica matematica de la estrategia: como se calcula el
cumulative funding, los percentiles globales, la strength de cada senal, y como
se decide LONG/SHORT/nada para cada par.

Disenado deliberadamente sin async/DB/red: las funciones reciben datos en memoria
(numpy arrays, listas) y devuelven datos en memoria. Esto cumple el Mandamiento 4
de ARCHITECTURE.md ("las funciones puras viven separadas de la I/O").

Los adapters live.py (lee DB) y backtest.py (lee DataFrame) traducen sus datos a
los tipos que estas funciones esperan.
"""

from __future__ import annotations

import logging

import numpy as np

log = logging.getLogger("alpha_bot.signals.funding_rate.core")

# Funding rate en Binance se publica cada 8h. Margen de tolerancia: 1h.
# Si la distancia entre dos readings consecutivos en una ventana supera 9h, hay un gap.
FUNDING_INTERVAL_HOURS = 8
FUNDING_GAP_TOLERANCE_HOURS = 1


def rolling_cumulative(
    rates: list[float] | np.ndarray,
    lookback: int,
    timestamps: list | np.ndarray | None = None,
    symbol: str | None = None,
) -> np.ndarray:
    """
    Suma rolling de los ultimos `lookback` valores.

    Para una serie de funding rates, devuelve el cumulative funding al final de
    cada ventana de N readings. La ventana se mueve de a uno: el primer valor
    valido esta en el indice (lookback - 1).

    Vectorizado con cumsum trick para no usar loop de Python (importante para el
    sweep, que evalua millones de combinaciones).

    `timestamps` y `symbol` son opcionales y se usan SOLO para detectar gaps:
    si en una ventana de `lookback` readings la distancia temporal supera
    `lookback * FUNDING_INTERVAL_HOURS + FUNDING_GAP_TOLERANCE_HOURS` horas, se loggea
    un warning porque el cumulative resultante representa una ventana temporal
    mas larga que la asumida (24h con lookback=3). Esto no aborta el calculo
    porque en backtest hay gaps naturales (pares nuevos al principio) y abortar
    rompería el sweep entero. Solo deja huella en logs.
    """
    arr = np.asarray(rates, dtype=np.float64)
    if len(arr) < lookback:
        return np.array([], dtype=np.float64)
    cs = np.cumsum(arr)
    cum = cs[lookback - 1:].copy()
    cum[1:] -= cs[:-lookback]

    if timestamps is not None and len(timestamps) >= lookback:
        ts_arr = np.asarray(timestamps, dtype="datetime64[s]")
        # Una ventana de `lookback` readings abarca (lookback - 1) intervalos de
        # 8h entre el primero y el ultimo timestamp. Hasta el 10/06/2026 el
        # umbral usaba `lookback * 8h + 1h` — un intervalo entero de mas — asi
        # que UNA lectura faltante (el caso para el que se escribio este
        # warning) nunca disparaba: con lookback=3, una falta da un span de 24h
        # y el umbral viejo era 25h. Solo se detectaban 2+ faltantes.
        expected_max_hours = (
            (lookback - 1) * FUNDING_INTERVAL_HOURS + FUNDING_GAP_TOLERANCE_HOURS
        )
        expected_max_seconds = expected_max_hours * 3600
        spans = (ts_arr[lookback - 1:] - ts_arr[: len(ts_arr) - (lookback - 1)]).astype("int64")
        gap_count = int((spans > expected_max_seconds).sum())
        if gap_count > 0:
            log.warning(
                "rolling_cumulative: %d ventanas con gap temporal mayor a %dh (symbol=%s, lookback=%d)",
                gap_count,
                expected_max_hours,
                symbol or "unknown",
                lookback,
            )

    return cum


def strength_long(global_pct: float, percentile_long: float) -> float:
    """
    Strength ABSOLUTA para una senal LONG (cumulative bajo P_long).

    Que tan profundo en la cola izquierda esta el cumulative actual, en escala
    percentil 0..P_long. Mas bajo el global_pct, mas fuerte la senal.

    Por que esta formula y no abs(cum - p_long) / abs(p_long):
        Cuando p_long es cercano a cero (situacion normal en la distribucion de
        funding), la formula vieja saturaba en 1.0 y todas las senales empataban.
        El bot terminaba decidiendo por orden alfabetico — bug silencioso que
        concentraba trades en BTC/ETH/AAVE.

    Devuelve un valor en [0, percentile_long].

    Nota: este valor es ASIMETRICO entre LONG y SHORT (con P15/P75, LONG va de
    0 a 15, SHORT va de 0 a 25). Para comparar señales LONG vs SHORT en una
    escala comun, usar strength_pct_long o strength_pct_short.
    """
    return max(0.0, percentile_long - global_pct)


def strength_short(global_pct: float, percentile_short: float) -> float:
    """Strength ABSOLUTA para SHORT (cumulative arriba de P_short). Simetrica a strength_long."""
    return max(0.0, global_pct - percentile_short)


def strength_pct_long(global_pct: float, percentile_long: float) -> float:
    """
    Strength NORMALIZADA de un LONG: % del maximo posible de su lado.

    El maximo posible de un LONG es percentile_long (cuando global_pct = 0).
    Devuelve el ratio en [0.0, 1.0].

    Para que: comparar señales LONG vs SHORT en una misma escala. Sin esto, un
    LONG strength=10 con P_long=15 (67% del maximo) parece "menor" que un
    SHORT strength=12 con P_short=75 (48% del maximo), pero el LONG esta mas
    extremo relativo a su propio rango.

    Returns 0.0 si percentile_long es 0 (evita division por cero).
    """
    if percentile_long <= 0:
        return 0.0
    abs_strength = strength_long(global_pct, percentile_long)
    return min(1.0, abs_strength / percentile_long)


def strength_pct_short(global_pct: float, percentile_short: float) -> float:
    """Strength NORMALIZADA de un SHORT: % del maximo posible (100 - percentile_short)."""
    max_short = 100.0 - percentile_short
    if max_short <= 0:
        return 0.0
    abs_strength = strength_short(global_pct, percentile_short)
    return min(1.0, abs_strength / max_short)


def percentiles_from_pool(all_cumulative: np.ndarray,
                          percentile_long: float,
                          percentile_short: float) -> tuple[float, float]:
    """
    Calcula los thresholds P_long y P_short a partir del pool global de cumulatives.

    Importante: los percentiles se calculan sobre TODOS los pares juntos, no por par.
    Esto le da al threshold un significado "absoluto" basado en la historia
    completa (~6 anios) en vez de relativo a cada simbolo. Los pares nuevos
    heredan el threshold validado en pares con mas historia.
    """
    return (
        float(np.percentile(all_cumulative, percentile_long)),
        float(np.percentile(all_cumulative, percentile_short)),
    )


def global_percentile_of(value: float, sorted_pool: np.ndarray) -> float:
    """
    Devuelve el percentil global (0..100) en el que cae `value` dentro del pool.

    Ejemplo: si value es mas chico que el 5% del pool, global_percentile = 5.
    Se usa para reportar al ranking de Grafana y para calcular strength.
    """
    if len(sorted_pool) == 0:
        return 50.0
    return float(np.searchsorted(sorted_pool, value) / len(sorted_pool) * 100.0)


def classify_signal(current_cum: float,
                    global_pct: float,
                    p_long: float,
                    p_short: float,
                    percentile_long: float,
                    percentile_short: float) -> tuple[str | None, float, float]:
    """
    Decide la direccion (LONG/SHORT/None) y la strength para un cumulative dado.

    Devuelve (direction, strength_abs, strength_pct):
      - ('LONG',  strength_abs, strength_pct) si cumulative <= p_long
      - ('SHORT', strength_abs, strength_pct) si cumulative >= p_short
      - (None, 0.0, 0.0) si esta en zona neutral

    strength_abs: en puntos de percentil (escala asimetrica entre LONG y SHORT).
    strength_pct: % del maximo posible de cada lado (escala 0..1 simetrica).
    """
    if current_cum <= p_long:
        return (
            "LONG",
            strength_long(global_pct, percentile_long),
            strength_pct_long(global_pct, percentile_long),
        )
    if current_cum >= p_short:
        return (
            "SHORT",
            strength_short(global_pct, percentile_short),
            strength_pct_short(global_pct, percentile_short),
        )
    return (None, 0.0, 0.0)
