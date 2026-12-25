"""
Backtesting Engine.

Simple, transparent, no black box. Fixed stake always.
Iterates over historical signals and simulates trades.

Fees: 0.05% taker + 0.02% slippage por lado = 0.07% por lado = 0.14% round trip.
Tanto entry como exit son taker porque el live usa `create_market_order`
(executor.py:166). El backtest viejo asumia maker en entry, lo que subestimaba
fees ~0.03% por trade. Fees reales de Binance Futures USDT-M Perpetuos VIP 0
sin descuento BNB (verificado 28/05/2026 contra tradersunion, bitdegree,
dappgrid). Slippage es asuncion de modelo, no es fee de Binance.

Optimized: uses numpy arrays instead of pandas iterrows for 20-50x speedup.
"""

import logging
from dataclasses import dataclass

import numpy as np
import pandas as pd

from src.signals.funding_rate import compute_funding_signals_backtest
from src.backtest.metrics import compute_metrics, compare_vs_benchmarks, format_report

log = logging.getLogger("alpha_bot.backtest")

# Fees reales de Binance Futures USDT-M Perpetuos para VIP 0 sin descuento BNB.
# Fuente: paginas oficiales (binance.com/en/fee/futureFee) y verificacion cruzada
# con tradersunion, bitdegree, dappgrid (28/05/2026).
#
# Los valores se mudaron a src/fees.py (07/08/2026) porque este modulo importa
# pandas: quien solo queria las constantes se llevaba 38 MB de arriba, y en el
# VPS de 961 MB sin swap eso alimentaba los OOM kills. Se re-exportan aca para
# no romper a los ~8 modulos que ya importaban de engine.
from src.fees import (  # noqa: F401  (re-export por compatibilidad)
    MAKER_FEE, ROUND_TRIP_FEE, SLIPPAGE, TAKER_FEE,
)


@dataclass
class BacktestConfig:
    initial_capital: float = 1000.0
    stake_amount: float = 200.0          # Fixed $200 per trade (NEVER compounding)
    max_open_positions: int = 2
    stop_loss_pct: float = 2.0           # 2% stop loss
    take_profit_pct: float = 4.0         # 4% take profit
    max_hold_hours: float = 48.0         # Close after 48h regardless
    min_hold_hours: float = 4.0          # Don't close before 4h (avoid noise)
    # Funding signal params
    lookback_readings: int = 3
    percentile_long: float = 10.0
    percentile_short: float = 90.0


def preprocess_candles(candles_df: pd.DataFrame) -> dict:
    """
    Convert candles DataFrame to numpy arrays for fast simulation.

    Returns dict: {symbol: (timestamps, highs, lows, closes)}
    Call this ONCE before running many backtests on the same candle data.
    """
    candle_arrays = {}
    for symbol, group in candles_df.groupby("symbol"):
        g = group.sort_values("timestamp").reset_index(drop=True)
        candle_arrays[symbol] = (
            g["timestamp"].values,                       # datetime64[ns]
            g["high"].values.astype(np.float64),
            g["low"].values.astype(np.float64),
            g["close"].values.astype(np.float64),
        )
    return candle_arrays


def run_backtest(
    funding_df: pd.DataFrame,
    candles_df: pd.DataFrame,
    config: BacktestConfig | None = None,
) -> dict:
    """
    Run backtest of funding rate mean reversion strategy.

    Args:
        funding_df: DataFrame with [symbol, timestamp, rate]
        candles_df: DataFrame with [symbol, timestamp, close, high, low]
        config: Backtest configuration

    Returns:
        Dict with metrics, benchmarks, trades_df, report
    """
    if config is None:
        config = BacktestConfig()

    log.info("Running backtest with config: %s", config)

    # Generate signals
    signals = compute_funding_signals_backtest(
        funding_df,
        lookback_readings=config.lookback_readings,
        percentile_long=config.percentile_long,
        percentile_short=config.percentile_short,
    )

    log.info("Generated %d signals from funding data", len(signals))

    if not signals:
        log.warning("No signals generated — cannot run backtest")
        return {"metrics": {}, "trades": pd.DataFrame(), "report": "No signals generated"}

    # Simulate trades
    trades = _simulate_trades(signals, candles_df, config)

    log.info("Simulated %d trades", len(trades))

    if not trades:
        log.warning("No trades executed from signals")
        return {"metrics": {}, "trades": pd.DataFrame(), "report": "No trades executed"}

    trades_df = pd.DataFrame(trades)
    trades_df["entry_time"] = pd.to_datetime(trades_df["entry_time"])
    trades_df["exit_time"] = pd.to_datetime(trades_df["exit_time"])

    # Compute metrics
    metrics = compute_metrics(trades_df, initial_capital=config.initial_capital)

    # Compare vs benchmarks
    benchmarks = compare_vs_benchmarks(
        trades_df, candles_df, initial_capital=config.initial_capital
    )

    report = format_report(metrics, benchmarks)

    return {
        "metrics": metrics,
        "benchmarks": benchmarks,
        "trades": trades_df,
        "report": report,
    }


def _simulate_trades(
    signals: list[dict],
    candles,
    config: BacktestConfig,
) -> list[dict]:
    """
    Simulate trades from signals using candle data.

    Args:
        signals: list of signal dicts
        candles: pandas DataFrame OR pre-processed dict from preprocess_candles()
        config: BacktestConfig

    Rules:
    - Fixed stake per trade (NEVER compound)
    - Max N open positions
    - SL/TP based on percentages
    - Time-based exit if max_hold_hours exceeded
    - Fees applied on entry and exit
    """
    # Accept both DataFrame and pre-processed numpy arrays
    if isinstance(candles, pd.DataFrame):
        candle_arrays = preprocess_candles(candles)
    else:
        candle_arrays = candles

    trades = []
    open_positions: list[dict] = []

    # Sort signals by timestamp
    signals = sorted(signals, key=lambda s: s["timestamp"])

    # Pre-compute timedelta thresholds
    min_hold_td = np.timedelta64(int(config.min_hold_hours * 3600), 's')
    max_hold_td = np.timedelta64(int(config.max_hold_hours * 3600), 's')

    for signal in signals:
        symbol = signal["symbol"]
        signal_time = signal["timestamp"]

        # Convert to numpy datetime64 if needed
        if isinstance(signal_time, pd.Timestamp):
            sig_ts = signal_time.to_datetime64()
        else:
            sig_ts = np.datetime64(signal_time)

        # First, check and close expired open positions
        still_open = []
        for pos in open_positions:
            result = _check_exit_np(
                pos, candle_arrays, sig_ts, min_hold_td, max_hold_td, config,
            )
            if result is not None:
                trades.append(result)
            else:
                still_open.append(pos)
        open_positions = still_open

        # Skip if max positions reached
        if len(open_positions) >= config.max_open_positions:
            continue

        # Skip if already have position in this symbol
        if any(p["symbol"] == symbol for p in open_positions):
            continue

        # Get entry candle (next candle after signal)
        if symbol not in candle_arrays:
            continue

        ts_arr, _, _, close_arr = candle_arrays[symbol]

        # Use searchsorted for O(log n) lookup instead of O(n) mask
        entry_idx = np.searchsorted(ts_arr, sig_ts, side='right')
        if entry_idx >= len(ts_arr):
            continue

        entry_price = float(close_arr[entry_idx])
        entry_time = ts_arr[entry_idx]

        # Calculate SL/TP levels
        if signal["direction"] == "LONG":
            sl_price = entry_price * (1 - config.stop_loss_pct / 100)
            tp_price = entry_price * (1 + config.take_profit_pct / 100)
        else:
            sl_price = entry_price * (1 + config.stop_loss_pct / 100)
            tp_price = entry_price * (1 - config.take_profit_pct / 100)

        qty = config.stake_amount / entry_price
        # Entry fee: taker, no maker. El live abre con `create_market_order`
        # (executor.py), que SIEMPRE es taker. Antes el backtest asumia maker en
        # entry — eso subestimaba fees ~0.03% por trade y inflaba el PF.
        # Corregido 29/05/2026.
        entry_fee = config.stake_amount * (TAKER_FEE + SLIPPAGE)

        open_positions.append({
            "symbol": symbol,
            "direction": signal["direction"],
            "entry_time": entry_time,
            "entry_price": entry_price,
            "entry_idx": int(entry_idx),
            "qty": qty,
            "sl_price": sl_price,
            "tp_price": tp_price,
            "entry_fee": entry_fee,
            "signal": signal,
        })

    # Close any remaining open positions at last available price.
    # Nota: estos trades son artefactos del cutoff temporal del dataset, no
    # decisiones reales de salida. compute_metrics los puede filtrar via la
    # columna exit_reason == "end_of_data".
    for pos in open_positions:
        result = _force_close_np(pos, candle_arrays, config)
        if result is not None:
            trades.append(result)

    return trades


def _check_exit_np(
    position: dict,
    candle_arrays: dict,
    current_time,
    min_hold_td,
    max_hold_td,
    config: BacktestConfig,
) -> dict | None:
    """
    Check if position should be closed based on SL/TP/time.
    Uses numpy arrays for fast iteration.
    """
    symbol = position["symbol"]
    if symbol not in candle_arrays:
        return None

    ts_arr, high_arr, low_arr, close_arr = candle_arrays[symbol]
    entry_time = position["entry_time"]

    # O(log n) search for candle range
    start = np.searchsorted(ts_arr, entry_time, side='right')
    end = np.searchsorted(ts_arr, current_time, side='right')

    if start >= end:
        return None

    is_long = position["direction"] == "LONG"
    sl = position["sl_price"]
    tp = position["tp_price"]

    for i in range(start, end):
        held = ts_arr[i] - entry_time

        # SL SIEMPRE activo, incluso durante min_hold. El bot vivo ejecuta el SL
        # desde el minuto 0 (executor.check_exits chequea SL fuera del gate de
        # min_hold) y la decision de "dar mas peso a min_hold que al SL" fue
        # evaluada y RECHAZADA (CLAUDE.md: equivale a desactivar el SL por 8h).
        # Hasta el 10/06/2026 este loop salteaba TODAS las velas dentro del
        # min_hold (el `continue` estaba antes del chequeo de SL), asi que el
        # backtest simulaba un bot que aguantaba caidas de cualquier tamano las
        # primeras 8h — mas optimista que el bot real. Los numeros de referencia
        # calculados antes de esta fecha (incl. el sweep P12 long-only del 04/06)
        # llevan ese sesgo y requieren re-sweep para tener la referencia honesta.
        if is_long:
            if low_arr[i] <= sl:
                return _close_trade_np(position, sl, ts_arr[i], "stop_loss", config)
        else:
            if high_arr[i] >= sl:
                return _close_trade_np(position, sl, ts_arr[i], "stop_loss", config)

        # TP y time exit si respetan el min_hold (igual que el bot vivo).
        if held < min_hold_td:
            continue

        if is_long:
            if high_arr[i] >= tp:
                return _close_trade_np(position, tp, ts_arr[i], "take_profit", config)
        else:
            if low_arr[i] <= tp:
                return _close_trade_np(position, tp, ts_arr[i], "take_profit", config)

        if held >= max_hold_td:
            return _close_trade_np(
                position, float(close_arr[i]), ts_arr[i], "time_exit", config,
            )

    return None


def _close_trade_np(
    position: dict,
    exit_price: float,
    exit_time,
    exit_reason: str,
    config: BacktestConfig,
) -> dict:
    """Create a closed trade record."""
    stake = config.stake_amount
    exit_fee = stake * (TAKER_FEE + SLIPPAGE)
    total_fees = position["entry_fee"] + exit_fee

    ep = float(exit_price)
    entry_p = position["entry_price"]

    if position["direction"] == "LONG":
        pnl_pct = (ep - entry_p) / entry_p
    else:
        pnl_pct = (entry_p - ep) / entry_p

    pnl_usd = stake * pnl_pct

    return {
        "symbol": position["symbol"],
        "side": position["direction"],
        "entry_time": position["entry_time"],
        "exit_time": exit_time,
        "entry_price": entry_p,
        "exit_price": ep,
        "quantity": position["qty"],
        "pnl_usd": round(pnl_usd, 4),
        "pnl_pct": round(pnl_pct * 100, 4),
        "fees_usd": round(total_fees, 4),
        "exit_reason": exit_reason,
        "cumulative_funding": position["signal"].get("cumulative_funding", 0),
    }


def _force_close_np(
    position: dict,
    candle_arrays: dict,
    config: BacktestConfig,
) -> dict | None:
    """Force close a position at last available price."""
    symbol = position["symbol"]
    if symbol not in candle_arrays:
        return None

    ts_arr, _, _, close_arr = candle_arrays[symbol]

    return _close_trade_np(
        position, float(close_arr[-1]), ts_arr[-1], "end_of_data", config,
    )
