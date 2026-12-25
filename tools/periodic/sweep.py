"""
Parameter Sweep with Walk-Forward Validation.

Tests many parameter combinations using rolling walk-forward:
- Train on N days, test on M days, advance M days, repeat.
- Each config is scored ONLY on out-of-sample (test) performance.
- Stability across folds matters — a config that works in 1 fold and fails in 5 is rejected.

Results saved to: DB (sweep_results table) + CSV (reports/sweeps/sweep_results_YYYYMMDD.csv)

Optimized v2: numpy arrays + multiprocessing + vectorized signals + incremental save.

Usage:
    .venv/Scripts/python.exe run_sweep.py                # Full sweep
    .venv/Scripts/python.exe run_sweep.py --quick         # Quick (fewer combos)
"""

from src.utils.compat import patch_event_loop
patch_event_loop()

import argparse
import asyncio
import itertools
import logging
import os
import time
from datetime import datetime, UTC
from multiprocessing import Pool, cpu_count

import numpy as np
import pandas as pd

from src.config import load_config
from src.utils.logging import setup_logging
from src import db, pairs
from src.backtest.engine import BacktestConfig, _simulate_trades, preprocess_candles
from src.signals.funding_rate import (
    compute_funding_signals_backtest,
    fit_funding_thresholds,
    classify_signals_in_window,
)

log = logging.getLogger("alpha_bot.sweep")


# --- Parameter grid ---------------------------------------------------------
# El grid del sweep se define en config/sweep_grid.yaml — NO acá en el código.
# Eso permite correr sweeps distintos editando un YAML, sin tocar Python.
# Cargado en main() via _load_sweep_grid().
SWEEP_GRID_PATH = "config/sweep_grid.yaml"


def _load_sweep_grid() -> dict:
    """
    Lee config/sweep_grid.yaml (formato por-direccion desde 10/06/2026).

    Devuelve:
        directions: lista default de direcciones a correr (si no hay --direction)
        grids: {direccion: grid} con la dimension irrelevante colapsada a UN
               placeholder (long_only no usa percentile_short y viceversa) para
               que el producto cartesiano no multiplique combinaciones al pedo.
               El placeholder NO genera senales del lado apagado: la direccion
               se aplica por flag en el generador, no por percentil truco.
        grid_quick / quick_direction: grid de humo para --quick.
    """
    import yaml
    with open(SWEEP_GRID_PATH, encoding="utf-8") as f:
        cfg = yaml.safe_load(f)

    directions = list(cfg.get("directions", ["long_only"]))
    grids: dict = {}
    for d, grid in (cfg.get("grids") or {}).items():
        g = dict(grid)
        if d == "long_only":
            g["percentile_short"] = [100.0]
        elif d == "short_only":
            g["percentile_long"] = [0.0]
        grids[d] = g

    quick = dict(cfg.get("grid_quick") or {})
    quick_direction = quick.pop("direction", "long_only")
    quick.setdefault("percentile_short", [100.0])
    quick.setdefault("percentile_long", [0.0])

    return {
        "directions": directions,
        "grids": grids,
        "grid_quick": quick,
        "quick_direction": quick_direction,
    }


# Universo de candidatos para el sweep — viene de config/pairs.yaml (lista `approved`).
# Si querés cambiar qué pares se usan, editá ese archivo, no éste.
APPROVED_PAIRS = pairs.approved()

# --- Walk-forward config ----------------------------------------------------
TRAIN_DAYS = 90
TEST_DAYS = 30
STEP_DAYS = 30      # Advance by this much each fold
MIN_TRADES_PER_FOLD = 5
MIN_TOTAL_TRADES = 20
MIN_FOLDS_REQUIRED = 3


def generate_configs(grid: dict) -> list[dict]:
    """Generate all parameter combinations from grid."""
    keys = list(grid.keys())
    values = list(grid.values())
    combos = list(itertools.product(*values))
    # strict=True: combo sale de product(*values) y values tiene el largo de
    # keys, asi que un desajuste significaria que el grid se corrompio.
    return [dict(zip(keys, combo, strict=True)) for combo in combos]


def create_walk_forward_folds(
    min_date: pd.Timestamp,
    max_date: pd.Timestamp,
) -> list[tuple[pd.Timestamp, pd.Timestamp, pd.Timestamp, pd.Timestamp]]:
    """Create walk-forward folds: (train_start, train_end, test_start, test_end)."""
    folds = []
    train_start = min_date

    while True:
        train_end = train_start + pd.Timedelta(days=TRAIN_DAYS)
        test_start = train_end
        test_end = test_start + pd.Timedelta(days=TEST_DAYS)

        if test_end > max_date:
            break

        folds.append((train_start, train_end, test_start, test_end))
        train_start += pd.Timedelta(days=STEP_DAYS)

    return folds


# --- Pre-sliced candle arrays per fold (avoid repeated filtering) -----------

def preslice_candles_per_fold(candle_arrays: dict, folds: list) -> list[dict]:
    """
    Pre-slice candle arrays for each fold's test period.
    Returns list of dicts (one per fold), each: {symbol: (ts, h, l, c)}.
    This avoids re-filtering 1.5M candles on every config evaluation.
    """
    sliced = []
    for _, _, test_start, test_end in folds:
        buffer_end = test_end + pd.Timedelta(days=5)
        start_np = test_start.to_datetime64()
        end_np = buffer_end.to_datetime64()

        fold_arrays = {}
        for symbol, (ts, h, l, c) in candle_arrays.items():
            # Binary search for slice boundaries
            i_start = np.searchsorted(ts, start_np, side='left')
            i_end = np.searchsorted(ts, end_np, side='right')
            if i_start < i_end:
                fold_arrays[symbol] = (ts[i_start:i_end], h[i_start:i_end],
                                       l[i_start:i_end], c[i_start:i_end])
        sliced.append(fold_arrays)
    return sliced


# --- Core evaluation functions -----------------------------------------------

def run_backtest_on_fold(
    signals: list[dict],
    fold_candles: dict,
    params: dict,
    test_start: pd.Timestamp,
    test_end: pd.Timestamp,
) -> dict:
    """Run backtest on a specific fold's test period."""
    # Filter signals to test window
    start_ts = test_start.to_datetime64()
    end_ts = test_end.to_datetime64()

    period_signals = []
    for s in signals:
        t = s["timestamp"]
        ts_val = t.to_datetime64() if isinstance(t, pd.Timestamp) else np.datetime64(t)
        if start_ts <= ts_val < end_ts:
            period_signals.append(s)

    if len(period_signals) < MIN_TRADES_PER_FOLD:
        return {"valid": False}

    config = BacktestConfig(
        stake_amount=200.0,
        max_open_positions=2,
        stop_loss_pct=params["stop_loss_pct"],
        take_profit_pct=params["take_profit_pct"],
        max_hold_hours=params["max_hold_hours"],
        min_hold_hours=params["min_hold_hours"],
        percentile_long=params["percentile_long"],
        percentile_short=params["percentile_short"],
    )

    trades = _simulate_trades(period_signals, fold_candles, config)

    # Excluir cierres "end_of_data": son artefactos del cutoff del fold
    # (posiciones forzadas a cerrar en la ultima candle del slice), no
    # decisiones reales del bot. compute_metrics ya los filtraba para los
    # backtests sueltos; el sweep los contaba en sus metricas de fold.
    trades = [t for t in trades if t.get("exit_reason") != "end_of_data"]

    if len(trades) < MIN_TRADES_PER_FOLD:
        return {"valid": False}

    # Compute metrics (all numpy, no loops)
    pnl = np.array([t["pnl_usd"] - t["fees_usd"] for t in trades])
    gross_profit = pnl[pnl > 0].sum() if (pnl > 0).any() else 0.0
    gross_loss = abs(pnl[pnl <= 0].sum()) if (pnl <= 0).any() else 0.0
    # Bug fix 28/05/2026: cuando gross_loss=0 (fold sin perdidas), PF era 0 en
    # vez de inf. Eso inflaba la pf_std de la config y penalizaba el score
    # injustamente. Usamos gross_profit como proxy de "pf alto sin perdidas" —
    # un fold sin perdedoras es un fold excelente, no neutro.
    if gross_loss > 0:
        profit_factor = gross_profit / gross_loss
    elif gross_profit > 0:
        # Fold sin perdedoras: PF excepcionalmente alto. Capeamos en 10 para
        # que un solo fold extraordinario no domine la pf_mean del sweep.
        profit_factor = 10.0
    else:
        # Sin trades ganadores ni perdedores (no deberia pasar con MIN_TRADES_PER_FOLD)
        profit_factor = 0.0
    wins = int((pnl > 0).sum())
    total = len(pnl)

    equity_curve = np.cumsum(pnl) + 1000
    peak = np.maximum.accumulate(equity_curve)
    dd = (peak - equity_curve) / peak * 100
    max_dd = float(dd.max())

    return {
        "valid": True,
        "trades": total,
        "wins": wins,
        "win_rate": wins / total * 100,
        "profit_factor": round(profit_factor, 3),
        "avg_pnl": round(float(pnl.mean()), 2),
        "total_pnl": round(float(pnl.sum()), 2),
        "max_drawdown": round(max_dd, 2),
    }


def evaluate_config(params: dict) -> dict | None:
    """
    Evaluate one parameter config across all walk-forward folds.
    Uses global shared data from worker init.

    Modo standard: las señales son las mismas para todos los folds (cache
    key = (pl, ps)). Tiene look-ahead bias en los percentiles globales.

    Modo strict walk-forward (cuando `_w_strict_mode` es True): cada fold
    tiene sus propias señales, generadas solo con datos hasta train_end
    (cache key = (pl, ps, fold_idx)). Sin look-ahead bias.
    """
    pl = params["percentile_long"]
    ps = params["percentile_short"]
    lb = params["lookback_readings"]

    if not _w_strict_mode:
        # Modo viejo: una sola lista de señales para todos los folds
        signals = _w_signal_cache.get((pl, ps, lb), [])
        if len(signals) < MIN_TOTAL_TRADES:
            return None
        signals_per_fold = [signals] * len(_w_folds)
    else:
        # Strict: cada fold con sus propias señales (calculadas con datos del fold)
        signals_per_fold = [
            _w_signal_cache.get((pl, ps, lb, fold_idx), [])
            for fold_idx in range(len(_w_folds))
        ]
        # Total trades sumados — necesitamos al menos MIN_TOTAL_TRADES en TODO el sweep
        total_signals = sum(len(s) for s in signals_per_fold)
        if total_signals < MIN_TOTAL_TRADES:
            return None

    fold_results = []
    for fold_idx, (train_start, train_end, test_start, test_end) in enumerate(_w_folds):
        fold_candles = _w_fold_candles[fold_idx]
        fold_signals = signals_per_fold[fold_idx]
        result = run_backtest_on_fold(
            fold_signals, fold_candles, params, test_start, test_end,
        )
        if result["valid"]:
            fold_results.append(result)

    if len(fold_results) < MIN_FOLDS_REQUIRED:
        return None

    # Aggregate across folds (all numpy)
    all_pf = np.array([r["profit_factor"] for r in fold_results])
    all_avg_pnl = np.array([r["avg_pnl"] for r in fold_results])
    all_trades = np.array([r["trades"] for r in fold_results])
    all_dd = np.array([r["max_drawdown"] for r in fold_results])
    all_wr = np.array([r["win_rate"] for r in fold_results])

    total_trades = int(all_trades.sum())
    if total_trades < MIN_TOTAL_TRADES:
        return None

    pf_std = float(all_pf.std())
    pf_mean = float(all_pf.mean())
    profitable_folds = int((all_pf > 1.0).sum())
    consistency = profitable_folds / len(fold_results)

    return {
        **params,
        "folds": len(fold_results),
        "total_trades": total_trades,
        "avg_trades_per_fold": round(float(all_trades.mean()), 1),
        "pf_mean": round(pf_mean, 3),
        "pf_std": round(pf_std, 3),
        "pf_min": round(float(all_pf.min()), 3),
        "pf_max": round(float(all_pf.max()), 3),
        "avg_pnl_mean": round(float(all_avg_pnl.mean()), 2),
        "win_rate_mean": round(float(all_wr.mean()), 1),
        "max_dd_mean": round(float(all_dd.mean()), 2),
        "max_dd_worst": round(float(all_dd.max()), 2),
        "consistency": round(consistency * 100, 0),
        "score": round(pf_mean * consistency * (1 / (1 + pf_std)), 3),
    }


# --- Multiprocessing worker (module-level for Windows pickle) ----------------
_w_signal_cache = None
_w_fold_candles = None
_w_folds = None
_w_strict_mode = False


def _worker_init(signal_cache, fold_candles, folds, strict_mode=False):
    """Initialize worker process with shared data."""
    global _w_signal_cache, _w_fold_candles, _w_folds, _w_strict_mode
    _w_signal_cache = signal_cache
    _w_fold_candles = fold_candles
    _w_folds = folds
    _w_strict_mode = strict_mode


async def _load_oi_lookup() -> dict:
    """
    Carga open_interest_hist (EXP-02) en arrays numpy por simbolo.

    Devuelve {symbol: (ts_ns_sorted, oi_values)} con timestamps en epoch-ns
    UTC para lookup binario con searchsorted.
    """
    rows = await db.fetch_all(
        "SELECT symbol, timestamp, oi_value FROM open_interest_hist "
        "WHERE symbol = ANY(%s) ORDER BY symbol, timestamp",
        (APPROVED_PAIRS,),
    )
    lookup: dict = {}
    df = pd.DataFrame(rows)
    if df.empty:
        return lookup
    df["timestamp"] = pd.to_datetime(df["timestamp"], utc=True)
    for sym, g in df.groupby("symbol"):
        lookup[sym] = (
            g["timestamp"].values.astype("datetime64[ns]").astype(np.int64),
            g["oi_value"].values.astype(np.float64),
        )
    return lookup


_HOUR_NS = 3_600_000_000_000


def _apply_oi_filter(signals: list[dict], lookup: dict, min_delta_pct: float) -> list[dict]:
    """
    EXP-02: deja pasar solo señales cuyo OI crecio >= min_delta_pct% en las
    24h previas. Tolerancia de matching: el punto "ahora" debe estar a <=1h
    del timestamp de la señal, el punto "hace 24h" a <=2h del objetivo.
    Señal sin OI suficiente se descarta (pre-registrado).
    """
    out = []
    thr = min_delta_pct / 100.0
    for s in signals:
        arr = lookup.get(s["symbol"])
        if arr is None:
            continue
        ts_arr, oi_arr = arr
        sig_ns = pd.Timestamp(s["timestamp"]).value
        i_now = np.searchsorted(ts_arr, sig_ns, side="right") - 1
        if i_now < 0 or sig_ns - ts_arr[i_now] > _HOUR_NS:
            continue
        prev_target = sig_ns - 24 * _HOUR_NS
        i_prev = np.searchsorted(ts_arr, prev_target, side="right") - 1
        if i_prev < 0 or prev_target - ts_arr[i_prev] > 2 * _HOUR_NS:
            continue
        oi_prev = oi_arr[i_prev]
        if oi_prev <= 0:
            continue
        if oi_arr[i_now] / oi_prev - 1.0 >= thr:
            out.append(s)
    return out


def _build_signal_cache(
    funding_df: pd.DataFrame,
    signal_keys: list[tuple[float, float, int]],
    folds: list,
    strict: bool,
    long_only: bool = False,
    short_only: bool = False,
    per_pair: bool = False,
    oi_filter: tuple | None = None,
) -> dict:
    """
    Construye el cache de señales para el sweep.

    signal_keys: lista de tuplas (percentile_long, percentile_short, lookback).
    El lookback es parte de la clave porque distintos lookbacks generan señales
    distintas (acumulan más o menos readings de funding).

    Standard mode (strict=False):
        Para cada (pl, ps, lb), genera señales UNA vez sobre todo el dataset.
        Cache: dict {(pl, ps, lb): list[signal]}.
        Mas rapido pero con look-ahead bias: los percentiles P_long/P_short
        se calculan sobre el pool global de cumulatives, incluyendo datos
        del futuro relativo a cada fold de test.

    Strict mode (strict=True):
        Two-step walk-forward correcto:
          1. fit_funding_thresholds usando funding_df hasta train_end del fold,
             para calcular P_long y P_short SIN ver el futuro.
          2. classify_signals_in_window usando esos thresholds sobre el funding
             del TEST WINDOW del fold. Las señales generadas tienen timestamps
             EN el test window, no en train.
        Cache: dict {(pl, ps, lb, fold_idx): list[signal]} con señales del test.

        Bug previo (corregido el 27/05/2026): la implementacion anterior generaba
        señales sobre el train_funding y las filtraba al test window. Como las
        señales solo existian en train (timestamps <= train_end), el filtro al
        test window (timestamps >= test_start = train_end) daba SIEMPRE 0
        señales. Eso causo dos sweeps con 0/4500 y 0/4320 configs validas.

    long_only: si True, no se generan señales SHORT.
    per_pair: si True (EXP-01), los percentiles se calculan POR SIMBOLO contra
    la historia propia de cada par, no contra el pool global. Mismo rigor
    anti-leakage en modo strict (thresholds por par solo con train del fold).

    oi_filter: tupla (lookup, min_delta_pct) o None (EXP-02). Si esta presente,
    cada señal exige confirmacion de OI: el open interest del par tiene que
    haber crecido al menos min_delta_pct% en las 24h previas al timestamp de
    la señal. Señal sin dato de OI se descarta (pre-registrado: no operar a
    ciegas). El OI es dato PASADO al momento de la señal — no hay leakage.
    """
    cache: dict = {}
    if not strict:
        for pl, ps, lb in signal_keys:
            signals = compute_funding_signals_backtest(
                funding_df, lookback_readings=lb,
                percentile_long=pl, percentile_short=ps,
                long_only=long_only, short_only=short_only,
                per_pair=per_pair,
            )
            if oi_filter is not None:
                signals = _apply_oi_filter(signals, *oi_filter)
            cache[(pl, ps, lb)] = signals
            print(f"  P{pl:.0f}/P{ps:.0f}/lb{lb}: {len(signals):,} signals", flush=True)
        return cache

    # Strict: dos fases por fold (fit en train, classify en test)
    total = len(signal_keys) * len(folds)
    done = 0
    # El buffer "hacia atras" del test window debe cubrir el lookback mas grande
    # del grid, sino los primeros cumulatives de los lookbacks largos quedan vacios.
    max_lookback = max(lb for _, _, lb in signal_keys)
    for fold_idx, (train_start, train_end, test_start, test_end) in enumerate(folds):
        train_funding = funding_df[funding_df["timestamp"] <= train_end]
        # Test window: incluye los readings que entran en cumulative del test.
        # Tomamos max_lookback*8h hacia atras del test_start (8h = intervalo de
        # funding de Binance).
        buffer_hours = max_lookback * 8
        window_start = test_start - pd.Timedelta(hours=buffer_hours)
        test_funding = funding_df[
            (funding_df["timestamp"] >= window_start)
            & (funding_df["timestamp"] < test_end)
        ]
        if train_funding.empty or test_funding.empty:
            continue

        test_start_np = test_start.to_datetime64()
        test_end_np = test_end.to_datetime64()
        for pl, ps, lb in signal_keys:
            thresholds = fit_funding_thresholds(
                train_funding,
                lookback_readings=lb,
                percentile_long=pl,
                percentile_short=ps,
                per_pair=per_pair,
            )
            signals = classify_signals_in_window(
                test_funding, thresholds, long_only=long_only, short_only=short_only,
            )
            # Filtrar a señales con timestamp EN el test window (descarta las
            # del buffer que cubrian cumulatives pasadas pero no son del test).
            signals = [
                s for s in signals
                if test_start_np <= s["timestamp"].to_datetime64() < test_end_np
            ]
            if oi_filter is not None:
                signals = _apply_oi_filter(signals, *oi_filter)
            cache[(pl, ps, lb, fold_idx)] = signals
            done += 1
        if (fold_idx + 1) % 5 == 0 or fold_idx == len(folds) - 1:
            pct = done * 100 // total
            print(f"  Fold {fold_idx + 1}/{len(folds)} done — {done}/{total} cache entries ({pct}%)",
                  flush=True)
    return cache


async def main():
    parser = argparse.ArgumentParser(description="Parameter Sweep with Walk-Forward")
    parser.add_argument("--quick", action="store_true", help="Quick sweep (fewer combos)")
    parser.add_argument(
        "--strict-walk-forward",
        action="store_true",
        help=(
            "Strict walk-forward: en cada fold, los percentiles P_long/P_short "
            "se calculan SOLO con datos hasta train_end (no se usan datos del "
            "test o del futuro). Es lo metodologicamente correcto pero ~5-10x "
            "mas lento. Sin este flag, el sweep usa percentiles globales sobre "
            "todo el dataset (mas rapido pero con look-ahead bias)."
        ),
    )
    parser.add_argument(
        "--direction",
        choices=["long_only", "short_only", "both", "all"],
        default="all",
        help=(
            "Que direccion de la estrategia correr (default: all = todas las "
            "listadas en sweep_grid.yaml > directions, una tras otra). Cada "
            "direccion usa su propio grid del yaml."
        ),
    )
    parser.add_argument(
        "--per-pair-percentiles",
        action="store_true",
        help=(
            "EXP-01 (11/06/2026): los percentiles P_long/P_short se calculan "
            "POR PAR (cada simbolo contra su propia historia) en vez de sobre "
            "el pool global de las 36 monedas juntas. En modo strict, los "
            "thresholds por par se fitean solo con el train de cada fold "
            "(mismo rigor anti-leakage). CSVs salen con sufijo _perpair."
        ),
    )
    parser.add_argument(
        "--oi-min-delta",
        type=float,
        default=None,
        metavar="PCT",
        help=(
            "EXP-02 (11/06/2026): exigir confirmacion de open interest — la "
            "señal solo pasa si el OI del par crecio al menos PCT%% en las 24h "
            "previas (0 = 'al menos no cae'). Requiere open_interest_hist "
            "poblada (tools.ops.backfill_oi_metrics). Señal sin dato de OI se "
            "descarta. CSVs con sufijo _oiN."
        ),
    )
    parser.add_argument(
        "--date-from",
        type=str,
        default=None,
        metavar="YYYY-MM-DD",
        help=(
            "Fecha de inicio del rango de datos (inclusive). Permite correr el sweep "
            "sobre un subperiodo especifico. Usar con --date-to para split temporal "
            "(ej. --date-from 2020-01-01 --date-to 2023-01-01). "
            "Sin este flag usa todos los datos disponibles."
        ),
    )
    parser.add_argument(
        "--date-to",
        type=str,
        default=None,
        metavar="YYYY-MM-DD",
        help=(
            "Fecha de fin del rango de datos (inclusive). Ver --date-from."
        ),
    )
    args = parser.parse_args()

    cfg = load_config()
    setup_logging("INFO")
    await db.init_pool(cfg)

    try:
        # ── Load data ──────────────────────────────────────────────────────
        print("Loading data from DB...", flush=True)
        t0 = time.time()

        funding_rows = await db.fetch_all(
            "SELECT symbol, timestamp, rate FROM funding_rates "
            "WHERE symbol = ANY(%s) ORDER BY symbol, timestamp",
            (APPROVED_PAIRS,),
        )
        funding_df = pd.DataFrame(funding_rows)
        funding_df["timestamp"] = pd.to_datetime(funding_df["timestamp"], utc=True)

        candle_rows = await db.fetch_all(
            "SELECT symbol, timestamp, open, high, low, close, volume "
            "FROM candles WHERE timeframe = '1h' AND symbol = ANY(%s) ORDER BY symbol, timestamp",
            (APPROVED_PAIRS,),
        )
        candles_df = pd.DataFrame(candle_rows)
        candles_df["timestamp"] = pd.to_datetime(candles_df["timestamp"], utc=True)

        print(f"  Funding: {len(funding_df):,} rows", flush=True)
        print(f"  Candles: {len(candles_df):,} rows", flush=True)
        print(f"  Symbols: {funding_df['symbol'].nunique()}", flush=True)
        print(f"  Range:   {funding_df['timestamp'].min()} to {funding_df['timestamp'].max()}", flush=True)
        print(f"  Loaded in {time.time() - t0:.1f}s", flush=True)

        # ── Date range filter (split temporal) ─────────────────────────────
        if args.date_from or args.date_to:
            if args.date_from:
                cutoff_from = pd.Timestamp(args.date_from, tz="UTC")
                funding_df = funding_df[funding_df["timestamp"] >= cutoff_from]
                candles_df = candles_df[candles_df["timestamp"] >= cutoff_from]
            if args.date_to:
                cutoff_to = pd.Timestamp(args.date_to, tz="UTC") + pd.Timedelta(days=1)
                funding_df = funding_df[funding_df["timestamp"] < cutoff_to]
                candles_df = candles_df[candles_df["timestamp"] < cutoff_to]
            print(f"  [date filter] Range restricted to: "
                  f"{funding_df['timestamp'].min().date()} -> {funding_df['timestamp'].max().date()} "
                  f"({len(funding_df):,} funding rows)", flush=True)

        # ── Pre-process candles to numpy ────────────────────────────────────
        print("Pre-processing candles to numpy arrays...", flush=True)
        t0 = time.time()
        candle_arrays = preprocess_candles(candles_df)
        del candles_df  # Free ~200MB
        print(f"  {len(candle_arrays)} symbols in {time.time() - t0:.1f}s", flush=True)

        # ── Walk-forward folds ──────────────────────────────────────────────
        min_date = funding_df["timestamp"].min()
        max_date = funding_df["timestamp"].max()
        folds = create_walk_forward_folds(min_date, max_date)
        print(f"  Walk-forward folds: {len(folds)}", flush=True)
        print(f"    First: {folds[0][2].strftime('%Y-%m-%d')} to {folds[0][3].strftime('%Y-%m-%d')}", flush=True)
        print(f"    Last:  {folds[-1][2].strftime('%Y-%m-%d')} to {folds[-1][3].strftime('%Y-%m-%d')}", flush=True)

        # ── Pre-slice candles per fold ──────────────────────────────────────
        print("Pre-slicing candles per fold...", flush=True)
        t0 = time.time()
        fold_candles = preslice_candles_per_fold(candle_arrays, folds)
        del candle_arrays  # Free — we only need per-fold slices now
        print(f"  Done in {time.time() - t0:.1f}s", flush=True)

        # ── Plan de corridas por direccion (formato nuevo 10/06/2026) ──────
        sweep_cfg = _load_sweep_grid()
        if args.quick:
            run_plan = [(sweep_cfg["quick_direction"], sweep_cfg["grid_quick"])]
        elif args.direction != "all":
            run_plan = [(args.direction, sweep_cfg["grids"][args.direction])]
        else:
            run_plan = [(d, sweep_cfg["grids"][d]) for d in sweep_cfg["directions"]]

        print(f"\nGrid desde {SWEEP_GRID_PATH} | direcciones: {[d for d, _ in run_plan]}", flush=True)

        # ── OI lookup (EXP-02) ──────────────────────────────────────────────
        oi_filter = None
        if args.oi_min_delta is not None:
            print(f"Cargando OI historico (umbral delta-24h >= {args.oi_min_delta}%)...",
                  flush=True)
            oi_lookup = await _load_oi_lookup()
            if not oi_lookup:
                raise SystemExit(
                    "open_interest_hist vacia — correr tools.ops.backfill_oi_metrics primero"
                )
            print(f"  OI: {sum(len(a[0]) for a in oi_lookup.values()):,} puntos "
                  f"en {len(oi_lookup)} pares", flush=True)
            oi_filter = (oi_lookup, args.oi_min_delta)

        results = []
        start_time = time.time()

        for direction, grid in run_plan:
            configs = generate_configs(grid)
            for c in configs:
                c["direction"] = direction
            long_only = direction == "long_only"
            short_only = direction == "short_only"

            # El lookback es parte de la clave: distintos lookbacks generan
            # señales distintas (acumulan más o menos readings de funding).
            signal_keys = sorted(set(
                (c["percentile_long"], c["percentile_short"], c["lookback_readings"])
                for c in configs
            ))

            print(f"\n{'=' * 70}", flush=True)
            print(f"DIRECCION {direction.upper()}: {len(configs)} combos | "
                  f"{len(signal_keys)} signal keys", flush=True)
            print("=" * 70, flush=True)

            if args.strict_walk_forward:
                print(f"Pre-computing signals PER FOLD (strict): "
                      f"{len(signal_keys)} keys x {len(folds)} folds", flush=True)
            else:
                print("Pre-computing signals (standard mode, global percentiles)...", flush=True)
            t0 = time.time()
            signal_cache = _build_signal_cache(
                funding_df, signal_keys, folds, args.strict_walk_forward,
                long_only=long_only, short_only=short_only,
                per_pair=args.per_pair_percentiles,
                oi_filter=oi_filter,
            )
            print(f"  Signals computed in {time.time() - t0:.1f}s", flush=True)

            total = len(configs)
            dir_results = []
            t_dir = time.time()

            # En modo strict, el signal_cache tiene 1 entrada por (key, fold)
            # — ~70x mas grande que en standard. Si lo serializamos con pickle
            # para mandarlo a N workers (Windows usa spawn, copia por worker),
            # se rompe por MemoryError. Por eso strict corre single-process.
            if args.strict_walk_forward:
                _worker_init(signal_cache, fold_candles, folds, strict_mode=True)
                for i, params in enumerate(configs, 1):
                    result = evaluate_config(params)
                    if result is not None:
                        dir_results.append(result)
                    if i % 20 == 0 or i == total:
                        elapsed = time.time() - t_dir
                        rate = i / elapsed
                        eta = (total - i) / rate if rate > 0 else 0
                        print(f"  {i}/{total} ({i * 100 // total}%) | "
                              f"{elapsed / 60:.1f}min elapsed | "
                              f"ETA {eta / 60:.1f}min | "
                              f"{len(dir_results)} valid", flush=True)
            else:
                n_workers = max(1, cpu_count() - 1)
                print(f"RUNNING ({total} configs x {len(folds)} folds, {n_workers} CPU cores)", flush=True)
                with Pool(n_workers, initializer=_worker_init,
                          initargs=(signal_cache, fold_candles, folds, False)) as pool:
                    for i, result in enumerate(pool.imap_unordered(evaluate_config, configs), 1):
                        if result is not None:
                            dir_results.append(result)
                        if i % 20 == 0 or i == total:
                            elapsed = time.time() - t_dir
                            rate = i / elapsed
                            eta = (total - i) / rate if rate > 0 else 0
                            print(f"  {i}/{total} ({i * 100 // total}%) | "
                                  f"{elapsed / 60:.1f}min elapsed | "
                                  f"ETA {eta / 60:.1f}min | "
                                  f"{len(dir_results)} valid", flush=True)

            print(f"  {direction}: {len(dir_results)} configs validas "
                  f"en {(time.time() - t_dir) / 60:.1f}min", flush=True)
            results.extend(dir_results)
            # Liberar el cache de esta direccion antes de construir el siguiente
            # (en strict son cientos de miles de señales por direccion).
            del signal_cache

        del funding_df  # Free

        elapsed_total = time.time() - start_time
        print(f"\nSweep completed in {elapsed_total / 60:.1f} minutes", flush=True)
        print(f"Valid configs: {len(results)} (todas las direcciones)", flush=True)

        if not results:
            print("No configs passed the minimum criteria. Try --quick or check your data.", flush=True)
            return

        # ── Results ─────────────────────────────────────────────────────────
        results.sort(key=lambda r: r["score"], reverse=True)

        _DIR_SHORT = {"long_only": "LONG", "short_only": "SHORT", "both": "BOTH"}

        def _print_top10(label: str, sort_key, rows):
            print(f"\n{'=' * 70}", flush=True)
            print(label, flush=True)
            print("=" * 70, flush=True)
            print(f"{'#':>3} {'Dir':>5} {'P_L':>4} {'P_S':>4} {'LkB':>4} {'SL%':>5} {'TP%':>5} {'Hold':>5} {'MinH':>5} "
                  f"{'Folds':>5} {'Trades':>6} {'PF':>6} {'PF_std':>6} {'WR%':>5} {'AvgPnL':>7} "
                  f"{'MaxDD':>6} {'Cons%':>5} {'Score':>6}", flush=True)
            print("-" * 116, flush=True)
            sorted_rows = sorted(rows, key=sort_key, reverse=True)
            for i, r in enumerate(sorted_rows[:10]):
                print(f"{i+1:>3} {_DIR_SHORT.get(r.get('direction', '?'), '?'):>5} "
                      f"{r['percentile_long']:>4.0f} {r['percentile_short']:>4.0f} "
                      f"{r['lookback_readings']:>4.0f} "
                      f"{r['stop_loss_pct']:>5.1f} {r['take_profit_pct']:>5.1f} "
                      f"{r['max_hold_hours']:>5.0f} {r['min_hold_hours']:>5.0f} "
                      f"{r['folds']:>5} {r['total_trades']:>6} "
                      f"{r['pf_mean']:>6.2f} {r['pf_std']:>6.2f} "
                      f"{r['win_rate_mean']:>5.1f} {r['avg_pnl_mean']:>7.2f} "
                      f"{r['max_dd_worst']:>6.1f} {r['consistency']:>5.0f} {r['score']:>6.2f}", flush=True)

        # Tres rankings paralelos en vez de uno solo. El score es heuristico
        # (PF_mean * consistency / (1 + PF_std)) — util como resumen pero no
        # debe ser el unico criterio. Mostrar PF puro, consistency pura y score
        # juntos ayuda a ver si el "ganador" del score es consistente con
        # rankings simples. Si las tres listas tienen rotacion de configs entre
        # las primeras posiciones, el resultado es robusto. Si solo aparecen en
        # uno de los tres rankings, es probable que sea overfit del score.
        _print_top10(
            "TOP 10 BY SCORE  (PF_mean * consistency / (1+PF_std), heuristica)",
            lambda r: r["score"], results,
        )
        _print_top10(
            "TOP 10 BY PF_MEAN  (rentabilidad bruta)",
            lambda r: r["pf_mean"], results,
        )
        _print_top10(
            "TOP 10 BY CONSISTENCY  (regularidad mes a mes)",
            lambda r: (r["consistency"], r["pf_mean"]), results,
        )

        print("\nBOTTOM 3 (for comparison):", flush=True)
        print("-" * 105, flush=True)
        for r in results[-3:]:
            print(f"    P{r['percentile_long']:.0f}/P{r['percentile_short']:.0f} "
                  f"SL={r['stop_loss_pct']}% TP={r['take_profit_pct']}% "
                  f"Hold={r['max_hold_hours']}h "
                  f"PF={r['pf_mean']:.2f} +/-{r['pf_std']:.2f} "
                  f"Trades={r['total_trades']} "
                  f"Consistency={r['consistency']:.0f}%", flush=True)

        # Save to CSV
        save_cols = [
            "direction",
            "percentile_long", "percentile_short", "lookback_readings",
            "stop_loss_pct", "take_profit_pct",
            "max_hold_hours", "min_hold_hours", "folds", "total_trades",
            "avg_trades_per_fold", "pf_mean", "pf_std", "pf_min", "pf_max",
            "avg_pnl_mean", "win_rate_mean", "max_dd_mean", "max_dd_worst",
            "consistency", "score",
        ]
        df_results = pd.DataFrame(results)[save_cols]
        csv_date = datetime.now(UTC).strftime("%Y%m%d")
        os.makedirs("reports/sweeps", exist_ok=True)
        # Sufijo de direccion cuando se corre UNA sola (--direction): permite
        # correr varias direcciones del mismo periodo en paralelo como procesos
        # separados sin que se pisen el CSV.
        dir_tag = f"_{args.direction}" if args.direction != "all" else ""
        # Sufijo _perpair (EXP-01): que un CSV de percentil por par jamas se
        # confunda con uno de pool global del mismo dia.
        pp_tag = "_perpair" if args.per_pair_percentiles else ""
        if args.oi_min_delta is not None:
            pp_tag += f"_oi{args.oi_min_delta:g}"
        if args.date_from or args.date_to:
            range_tag = f"_{args.date_from or 'start'}_{args.date_to or 'end'}".replace("-", "")
            csv_path = f"reports/sweeps/sweep_results_{csv_date}{range_tag}{dir_tag}{pp_tag}.csv"
        else:
            csv_path = f"reports/sweeps/sweep_results_{csv_date}{dir_tag}{pp_tag}.csv"
        df_results.to_csv(csv_path, index=False)
        print(f"\nFull results saved to {csv_path} ({len(results)} rows)", flush=True)

        # Save to DB — EXCEPTO en modo per-pair (EXP-01): monte_carlo,
        # backtest_single y discovery toman "la ultima corrida" por
        # MAX(run_time) de sweep_results; si un experimento entrara ahi,
        # esas herramientas leerian configs de un modo que el bot vivo no
        # implementa. Los experimentos viven solo en su CSV _perpair.
        if args.per_pair_percentiles or args.oi_min_delta is not None:
            print("Modo experimental: resultados NO se guardan en DB (solo CSV).", flush=True)
        else:
            await _save_results_to_db(results)
            print("Results saved to DB table: sweep_results", flush=True)

        # Summary
        top = results[0]
        print(f"\n{'=' * 70}", flush=True)
        print("RECOMMENDATION", flush=True)
        print(f"{'=' * 70}", flush=True)
        print(f"Best config: [{top.get('direction', '?')}] "
              f"P{top['percentile_long']:.0f}/P{top['percentile_short']:.0f} "
              f"lookback={top['lookback_readings']} "
              f"SL={top['stop_loss_pct']}% TP={top['take_profit_pct']}% "
              f"MaxHold={top['max_hold_hours']}h MinHold={top['min_hold_hours']}h", flush=True)
        print(f"  Profit Factor:  {top['pf_mean']:.2f} (+/-{top['pf_std']:.2f}, range {top['pf_min']:.2f}-{top['pf_max']:.2f})", flush=True)
        print(f"  Win Rate:       {top['win_rate_mean']:.1f}%", flush=True)
        print(f"  Avg PnL/trade:  ${top['avg_pnl_mean']:.2f}", flush=True)
        print(f"  Worst Drawdown: {top['max_dd_worst']:.1f}%", flush=True)
        print(f"  Consistency:    {top['consistency']:.0f}% of folds profitable", flush=True)
        print(f"  Total trades:   {top['total_trades']} across {top['folds']} folds", flush=True)

        if top["pf_mean"] < 1.1:
            print("\n  WARNING: Even the best config has PF < 1.1 -- edge may be insufficient.", flush=True)
        elif top["consistency"] < 60:
            print(f"\n  WARNING: Low consistency ({top['consistency']:.0f}%) -- results unreliable.", flush=True)
        elif top["pf_std"] > 0.5:
            print(f"\n  WARNING: High variance (PF std={top['pf_std']:.2f}) -- unstable performance.", flush=True)
        else:
            print("\n  Config looks viable for paper trading.", flush=True)

    finally:
        await db.close_pool()


async def _save_results_to_db(results: list[dict]):
    """Save sweep results to DB."""
    await db.execute("""
        CREATE TABLE IF NOT EXISTS sweep_results (
            id SERIAL PRIMARY KEY,
            run_time TIMESTAMPTZ DEFAULT NOW(),
            percentile_long FLOAT,
            percentile_short FLOAT,
            lookback_readings INT,
            stop_loss_pct FLOAT,
            take_profit_pct FLOAT,
            max_hold_hours FLOAT,
            min_hold_hours FLOAT,
            folds INT,
            total_trades INT,
            pf_mean FLOAT,
            pf_std FLOAT,
            pf_min FLOAT,
            pf_max FLOAT,
            avg_pnl_mean FLOAT,
            win_rate_mean FLOAT,
            max_dd_mean FLOAT,
            max_dd_worst FLOAT,
            consistency FLOAT,
            score FLOAT
        )
    """)
    # Columnas agregadas despues de la creacion original de la tabla — las
    # filas de sweeps viejos quedan con NULL ahi.
    await db.execute(
        "ALTER TABLE sweep_results ADD COLUMN IF NOT EXISTS lookback_readings INT"
    )
    await db.execute(
        "ALTER TABLE sweep_results ADD COLUMN IF NOT EXISTS direction TEXT"
    )

    now = datetime.now(UTC)
    rows = []
    for r in results:
        rows.append((
            now, r.get("direction"),
            r["percentile_long"], r["percentile_short"],
            r["lookback_readings"],
            r["stop_loss_pct"], r["take_profit_pct"],
            r["max_hold_hours"], r["min_hold_hours"],
            r["folds"], r["total_trades"],
            r["pf_mean"], r["pf_std"], r["pf_min"], r["pf_max"],
            r["avg_pnl_mean"], r["win_rate_mean"],
            r["max_dd_mean"], r["max_dd_worst"],
            r["consistency"], r["score"],
        ))

    await db.execute_many(
        """
        INSERT INTO sweep_results (
            run_time, direction, percentile_long, percentile_short, lookback_readings,
            stop_loss_pct, take_profit_pct,
            max_hold_hours, min_hold_hours,
            folds, total_trades,
            pf_mean, pf_std, pf_min, pf_max,
            avg_pnl_mean, win_rate_mean,
            max_dd_mean, max_dd_worst,
            consistency, score
        ) VALUES (%s, %s, %s, %s, %s, %s, %s, %s, %s, %s, %s, %s, %s, %s, %s, %s, %s, %s, %s, %s, %s)
        """,
        rows,
    )


if __name__ == "__main__":
    asyncio.run(main())
