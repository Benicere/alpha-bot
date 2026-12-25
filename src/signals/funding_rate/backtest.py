"""
Adapter backtest de senales de funding rate: lee de un DataFrame en memoria.

A diferencia del adapter live (que lee de DB en async), este es sincronico y
opera sobre un pandas DataFrame con todas las readings historicas. Lo usa
run_backtest y el sweep, donde performance importa: vectorizamos por simbolo
con numpy y evitamos cualquier I/O.

La logica matematica delega 100% en core.py — este archivo solo arma los
arrays y empaqueta el resultado en formato dict (que el motor de backtest espera).
"""

from __future__ import annotations

import numpy as np
import pandas as pd

from src.signals.funding_rate import core


def fit_funding_thresholds(
    funding_df: pd.DataFrame,
    lookback_readings: int,
    percentile_long: float,
    percentile_short: float,
    per_pair: bool = False,
) -> dict:
    """
    Calcula los thresholds P_long y P_short usando un DataFrame de TRAIN.

    Devuelve un dict con:
        - 'p_long', 'p_short': los thresholds en escala de cumulative funding.
        - 'sorted_pool': numpy array ordenado del pool de cumulatives, usado
          para calcular el percentil global de cualquier valor nuevo.
        - 'lookback_readings': para que el caller no se equivoque al
          mantener consistencia entre train y test.

    Pensada para walk-forward estricto: train fit los thresholds,
    luego classify_in_window genera las señales en el test window
    aplicando esos thresholds fijos.
    """
    # per_pair=True (EXP-01, 11/06/2026): cada simbolo se mide contra SU propia
    # historia, no contra el pool global. La vara global mezclaba distribuciones
    # (lo que para DOGE es normal, para BTC es extremo). El rigor anti-leakage
    # es el mismo: el caller pasa solo datos de train.
    if per_pair:
        by_symbol: dict = {}
        for symbol, group in funding_df.groupby("symbol"):
            g = group.sort_values("timestamp")
            rates = g["rate"].values.astype(np.float64)
            timestamps = g["timestamp"].values
            if len(rates) < lookback_readings:
                continue
            cum = core.rolling_cumulative(
                rates, lookback_readings, timestamps=timestamps, symbol=symbol,
            )
            # Pool minimo por par: con menos de ~90 lecturas de cumulative
            # (~1 mes), un percentil por par es ruido puro — el par se saltea.
            if len(cum) < 90:
                continue
            p_long, p_short = core.percentiles_from_pool(
                cum, percentile_long, percentile_short,
            )
            by_symbol[symbol] = {
                "p_long": p_long,
                "p_short": p_short,
                "sorted_pool": np.sort(cum),
            }
        return {
            "per_pair": True,
            "by_symbol": by_symbol,
            # Campos globales en None: si un caller viejo los usa con un dict
            # per-pair, que falle ruidosamente y no con numeros silenciosos.
            "p_long": None, "p_short": None,
            "sorted_pool": np.array([], dtype=np.float64),
            "lookback_readings": lookback_readings,
            "percentile_long": percentile_long,
            "percentile_short": percentile_short,
        }

    all_cum_arrays: list[np.ndarray] = []
    for symbol, group in funding_df.groupby("symbol"):
        g = group.sort_values("timestamp")
        rates = g["rate"].values.astype(np.float64)
        timestamps = g["timestamp"].values
        if len(rates) < lookback_readings:
            continue
        cum = core.rolling_cumulative(
            rates, lookback_readings, timestamps=timestamps, symbol=symbol,
        )
        all_cum_arrays.append(cum)

    if not all_cum_arrays:
        return {
            "p_long": None, "p_short": None,
            "sorted_pool": np.array([], dtype=np.float64),
            "lookback_readings": lookback_readings,
            "percentile_long": percentile_long,
            "percentile_short": percentile_short,
        }

    all_cum = np.concatenate(all_cum_arrays)
    sorted_pool = np.sort(all_cum)
    p_long, p_short = core.percentiles_from_pool(
        all_cum, percentile_long, percentile_short,
    )
    return {
        "p_long": p_long,
        "p_short": p_short,
        "sorted_pool": sorted_pool,
        "lookback_readings": lookback_readings,
        "percentile_long": percentile_long,
        "percentile_short": percentile_short,
    }


def classify_signals_in_window(
    funding_df: pd.DataFrame,
    thresholds: dict,
    long_only: bool = False,
    short_only: bool = False,
) -> list[dict]:
    """
    Aplica thresholds pre-calculados (con fit_funding_thresholds) a un
    DataFrame de funding (típicamente el test window) y devuelve las señales.

    NO recalcula percentiles — usa los del dict thresholds. Eso es lo que hace
    valido el walk-forward estricto: los thresholds se fijan en train y se
    aplican (sin mirar) al test.

    Para que las señales tengan timestamps EN el periodo del funding_df que
    recibe, el caller debe haberlo filtrado al test window antes de llamar.

    long_only: si True, NO genera señales SHORT (saltea el bloque entero, no
    lo simula con un percentil imposible). Sirve para sweeps que prueban la
    hipotesis de que el lado SHORT no aporta edge estable.

    short_only: el espejo exacto — NO genera señales LONG. Permite testear si
    el lado SHORT tiene edge PROPIO: en los sweeps historicos el SHORT siempre
    corrio junto al LONG, asi que un SHORT malo podia venir subsidiado por un
    LONG bueno sin que se notara. Agregado 10/06/2026 (campania de sweeps).
    """
    if long_only and short_only:
        raise ValueError("long_only y short_only son mutuamente excluyentes")
    per_pair = bool(thresholds.get("per_pair"))
    lookback = thresholds["lookback_readings"]
    pl_cfg = thresholds["percentile_long"]
    ps_cfg = thresholds["percentile_short"]
    if not per_pair:
        if thresholds["p_long"] is None or len(thresholds["sorted_pool"]) == 0:
            return []
    elif not thresholds.get("by_symbol"):
        return []

    signals: list[dict] = []

    for symbol, group in funding_df.groupby("symbol"):
        if per_pair:
            sym_thr = thresholds["by_symbol"].get(symbol)
            if sym_thr is None:
                continue  # par sin historia suficiente en train: no opera
            p_long = sym_thr["p_long"]
            p_short = sym_thr["p_short"]
            sorted_pool = sym_thr["sorted_pool"]
        else:
            p_long = thresholds["p_long"]
            p_short = thresholds["p_short"]
            sorted_pool = thresholds["sorted_pool"]
        n_total = len(sorted_pool)

        g = group.sort_values("timestamp")
        rates = g["rate"].values.astype(np.float64)
        timestamps = g["timestamp"].values
        if len(rates) < lookback:
            continue
        cum_arr = core.rolling_cumulative(
            rates, lookback, timestamps=timestamps, symbol=symbol,
        )
        ts_arr = timestamps[lookback - 1:]

        # Percentil de cada cumulative segun el pool de train (global o del par)
        ranks = np.searchsorted(sorted_pool, cum_arr) / n_total * 100.0

        # LONG: cum <= p_long  (se saltea entero si short_only)
        long_mask = cum_arr <= p_long
        if not short_only and long_mask.any():
            long_strengths = np.maximum(0.0, pl_cfg - ranks[long_mask])
            # strict=True actua de assert gratis: los tres salen de la misma
            # mascara, asi que largos distintos serian un bug, no un caso a tolerar.
            for cum_val, ts_val, strength in zip(
                cum_arr[long_mask], ts_arr[long_mask], long_strengths, strict=True
            ):
                signals.append({
                    "symbol": symbol,
                    "timestamp": pd.Timestamp(ts_val),
                    "direction": "LONG",
                    "strength": float(strength),
                    "cumulative_funding": float(cum_val),
                    "percentile_threshold": p_long,
                })

        # SHORT: cum >= p_short  (se saltea entero si long_only)
        short_mask = cum_arr >= p_short
        if not long_only and short_mask.any():
            short_strengths = np.maximum(0.0, ranks[short_mask] - ps_cfg)
            # strict=True actua de assert gratis: los tres salen de la misma
            # mascara, asi que largos distintos serian un bug, no un caso a tolerar.
            for cum_val, ts_val, strength in zip(
                cum_arr[short_mask], ts_arr[short_mask], short_strengths, strict=True
            ):
                signals.append({
                    "symbol": symbol,
                    "timestamp": pd.Timestamp(ts_val),
                    "direction": "SHORT",
                    "strength": float(strength),
                    "cumulative_funding": float(cum_val),
                    "percentile_threshold": p_short,
                })

    return signals


def compute_funding_signals_backtest(
    funding_df: pd.DataFrame,
    lookback_readings: int = 3,
    percentile_long: float = 10.0,
    percentile_short: float = 90.0,
    long_only: bool = False,
    short_only: bool = False,
    per_pair: bool = False,
) -> list[dict]:
    """
    Genera senales historicas en una sola pasada (legacy API).

    Equivalente a fit_funding_thresholds + classify_signals_in_window sobre el
    MISMO funding_df. Tiene look-ahead bias si se usa para walk-forward porque
    los thresholds se calculan sobre TODO el dataset (incluido test futuro).

    Mantengo esta función por compatibilidad: el sweep en modo standard, el
    monte_carlo, los backtest_single y otros callers la usan. Para walk-forward
    estricto, usar fit_funding_thresholds + classify_signals_in_window.
    """
    thresholds = fit_funding_thresholds(
        funding_df, lookback_readings, percentile_long, percentile_short,
        per_pair=per_pair,
    )
    return classify_signals_in_window(
        funding_df, thresholds, long_only=long_only, short_only=short_only,
    )
