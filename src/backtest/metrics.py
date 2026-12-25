"""Performance metrics for backtesting. Always honest, never inflated."""

import numpy as np
import pandas as pd


def compute_metrics(trades_df: pd.DataFrame, initial_capital: float = 1000.0) -> dict:
    """
    Compute performance metrics from a DataFrame of closed trades.

    Required columns: pnl_usd, fees_usd, entry_time, exit_time

    ALL metrics use FIXED STAKE. No compounding. This is intentional to prevent
    inflated results (the previous bot showed +157% with compounding but -11% fixed).

    Filtra trades cerrados por `end_of_data` (29/05/2026): son artefactos del
    cutoff temporal del backtest (posiciones forzadas a cerrar al final del
    dataset), no decisiones reales del bot. Incluirlos distorsiona el PF.
    """
    if trades_df.empty:
        return _empty_metrics()

    if "exit_reason" in trades_df.columns:
        n_artefactos = int((trades_df["exit_reason"] == "end_of_data").sum())
        if n_artefactos > 0:
            trades_df = trades_df[trades_df["exit_reason"] != "end_of_data"].copy()
            if trades_df.empty:
                return _empty_metrics()

    net_pnl = trades_df["pnl_usd"] - trades_df["fees_usd"]
    wins = net_pnl[net_pnl > 0]
    losses = net_pnl[net_pnl <= 0]

    total_trades = len(trades_df)
    win_count = len(wins)
    loss_count = len(losses)
    win_rate = win_count / total_trades if total_trades > 0 else 0

    gross_profit = wins.sum() if len(wins) > 0 else 0
    gross_loss = abs(losses.sum()) if len(losses) > 0 else 0
    profit_factor = gross_profit / gross_loss if gross_loss > 0 else float("inf")

    total_net_pnl = net_pnl.sum()
    avg_win = wins.mean() if len(wins) > 0 else 0
    avg_loss = losses.mean() if len(losses) > 0 else 0
    edge_per_trade = net_pnl.mean()
    edge_per_trade_pct = edge_per_trade / initial_capital * 100

    # Equity curve (fixed stake — just cumulative sum of PnL)
    equity_curve = initial_capital + net_pnl.cumsum()
    peak = equity_curve.cummax()
    drawdown = (equity_curve - peak) / peak * 100
    max_drawdown_pct = abs(drawdown.min())

    # Sharpe ratio anualizado (252 dias habiles) calculado sobre returns DIARIOS.
    # La version vieja calculaba sobre PnL por trade y anualizaba con sqrt(365), lo
    # cual es matematicamente incorrecto (mezclaba unidades trade vs dia).
    # Corregido 28/05/2026.
    sharpe = 0.0
    if "exit_time" in trades_df.columns and len(net_pnl) > 1:
        df_for_sharpe = trades_df.copy()
        df_for_sharpe["net_pnl"] = net_pnl.values
        df_for_sharpe["day"] = pd.to_datetime(df_for_sharpe["exit_time"]).dt.normalize()
        daily_pnl = df_for_sharpe.groupby("day")["net_pnl"].sum()
        daily_returns = daily_pnl / initial_capital
        if len(daily_returns) > 1 and daily_returns.std() > 0:
            sharpe = float(daily_returns.mean() / daily_returns.std() * np.sqrt(252))

    # Time metrics
    if "entry_time" in trades_df.columns and "exit_time" in trades_df.columns:
        durations = trades_df["exit_time"] - trades_df["entry_time"]
        avg_hold_hours = durations.mean().total_seconds() / 3600
    else:
        avg_hold_hours = 0

    # Monthly breakdown
    monthly = _monthly_breakdown(trades_df, net_pnl)

    # Worst and best month
    if monthly:
        best_month = max(monthly, key=lambda m: m["pnl"])
        worst_month = min(monthly, key=lambda m: m["pnl"])
    else:
        best_month = worst_month = {"month": "N/A", "pnl": 0}

    return {
        "total_trades": total_trades,
        "win_count": win_count,
        "loss_count": loss_count,
        "win_rate": round(win_rate * 100, 1),
        "profit_factor": round(profit_factor, 2),
        "total_net_pnl": round(total_net_pnl, 2),
        "total_return_pct": round(total_net_pnl / initial_capital * 100, 2),
        "avg_win_usd": round(avg_win, 2),
        "avg_loss_usd": round(avg_loss, 2),
        "edge_per_trade_usd": round(edge_per_trade, 2),
        "edge_per_trade_pct": round(edge_per_trade_pct, 3),
        "max_drawdown_pct": round(max_drawdown_pct, 2),
        "sharpe_ratio": round(sharpe, 2),
        "avg_hold_hours": round(avg_hold_hours, 1),
        "total_fees": round(trades_df["fees_usd"].sum(), 2),
        "best_month": best_month,
        "worst_month": worst_month,
        "monthly": monthly,
        "equity_curve": equity_curve.tolist(),
    }


def compare_vs_benchmarks(
    trades_df: pd.DataFrame,
    candles_df: pd.DataFrame,
    initial_capital: float = 1000.0,
) -> dict:
    """
    Compare bot performance against benchmarks:
    1. Do nothing (0%)
    2. Hold BTC for the same period
    3. Hold ETH for the same period
    4. Weekly DCA into BTC

    This comparison is MANDATORY. If the bot doesn't beat all 3, it's not worth running.
    """
    if trades_df.empty:
        return {"error": "No trades to compare"}

    start_time = trades_df["entry_time"].min()
    end_time = trades_df["exit_time"].max()

    # Normalizamos timezone: candles vienen con UTC, trades a veces sin tz.
    # Sin esto, las comparaciones `btc["timestamp"] >= start_time` tiran TypeError.
    if candles_df["timestamp"].dt.tz is not None and start_time.tz is None:
        start_time = start_time.tz_localize("UTC")
        end_time = end_time.tz_localize("UTC")
    elif candles_df["timestamp"].dt.tz is None and start_time.tz is not None:
        start_time = start_time.tz_localize(None)
        end_time = end_time.tz_localize(None)

    net_pnl = (trades_df["pnl_usd"] - trades_df["fees_usd"]).sum()
    bot_final = initial_capital + net_pnl

    result = {
        "period_start": str(start_time),
        "period_end": str(end_time),
        "bot_return_pct": round(net_pnl / initial_capital * 100, 2),
        "bot_final_equity": round(bot_final, 2),
    }

    # Benchmark hold: BTC y ETH. Si no hay candles DENTRO del periodo del bot,
    # NO se hace fallback al rango completo (eso producia comparaciones falsas).
    # Corregido 28/05/2026: error explicito en lugar de fallback silencioso.
    for label, symbol in [("btc", "BTC/USDT:USDT"), ("eth", "ETH/USDT:USDT")]:
        candles_sym = candles_df[candles_df["symbol"] == symbol].sort_values("timestamp")
        if candles_sym.empty:
            result[f"{label}_hold_error"] = f"no candles for {symbol}"
            continue
        in_period = candles_sym[
            (candles_sym["timestamp"] >= start_time)
            & (candles_sym["timestamp"] <= end_time)
        ]
        if in_period.empty:
            result[f"{label}_hold_error"] = (
                f"no candles for {symbol} between {start_time} and {end_time}"
            )
            continue
        start_price = in_period["close"].iloc[0]
        end_price = in_period["close"].iloc[-1]
        ret = (end_price - start_price) / start_price
        result[f"{label}_hold_return_pct"] = round(ret * 100, 2)
        result[f"{label}_hold_final"] = round(initial_capital * (1 + ret), 2)
        result[f"beats_{label}_hold"] = net_pnl / initial_capital > ret

    # Do nothing
    result["do_nothing_return_pct"] = 0.0
    result["beats_do_nothing"] = net_pnl > 0

    return result


def _monthly_breakdown(trades_df: pd.DataFrame, net_pnl: pd.Series) -> list[dict]:
    """Break down PnL by month."""
    if "exit_time" not in trades_df.columns:
        return []

    df = trades_df.copy()
    df["net_pnl"] = net_pnl
    # tz_localize(None) antes de to_period: convertir a período mensual descarta
    # el timezone igual, pero avisando con un UserWarning en cada corrida. Sacarlo
    # explícitamente dice lo mismo sin ruido. Los exit_time vienen en UTC (de la
    # DB o del engine), así que descartar el tz no mueve ningún trade de mes.
    df["month"] = df["exit_time"].dt.tz_localize(None).dt.to_period("M")

    monthly = []
    for month, group in df.groupby("month"):
        monthly.append({
            "month": str(month),
            "trades": len(group),
            "pnl": round(group["net_pnl"].sum(), 2),
            "win_rate": round(
                (group["net_pnl"] > 0).sum() / len(group) * 100, 1
            ),
        })

    return monthly


def _empty_metrics() -> dict:
    return {
        "total_trades": 0,
        "win_count": 0,
        "loss_count": 0,
        "win_rate": 0,
        "profit_factor": 0,
        "total_net_pnl": 0,
        "total_return_pct": 0,
        "avg_win_usd": 0,
        "avg_loss_usd": 0,
        "edge_per_trade_usd": 0,
        "edge_per_trade_pct": 0,
        "max_drawdown_pct": 0,
        "sharpe_ratio": 0,
        "avg_hold_hours": 0,
        "total_fees": 0,
        "best_month": {"month": "N/A", "pnl": 0},
        "worst_month": {"month": "N/A", "pnl": 0},
        "monthly": [],
        "equity_curve": [],
    }


def format_report(metrics: dict, benchmarks: dict | None = None) -> str:
    """Format metrics into a readable report."""
    lines = [
        "=" * 60,
        "BACKTEST RESULTS (Fixed Stake — No Compounding)",
        "=" * 60,
        f"Total Trades:        {metrics['total_trades']}",
        f"Win Rate:            {metrics['win_rate']}%",
        f"Profit Factor:       {metrics['profit_factor']}",
        f"Total Net PnL:       ${metrics['total_net_pnl']}",
        f"Total Return:        {metrics['total_return_pct']}%",
        f"Edge per Trade:      ${metrics['edge_per_trade_usd']} ({metrics['edge_per_trade_pct']}%)",
        f"Max Drawdown:        {metrics['max_drawdown_pct']}%",
        f"Sharpe Ratio:        {metrics['sharpe_ratio']}",
        f"Avg Hold Time:       {metrics['avg_hold_hours']}h",
        f"Total Fees Paid:     ${metrics['total_fees']}",
        "",
        f"Best Month:          {metrics['best_month']['month']} (${metrics['best_month']['pnl']})",
        f"Worst Month:         {metrics['worst_month']['month']} (${metrics['worst_month']['pnl']})",
        "",
        "Monthly Breakdown:",
    ]

    for m in metrics.get("monthly", []):
        lines.append(
            f"  {m['month']}: {m['trades']} trades, ${m['pnl']}, WR={m['win_rate']}%"
        )

    if benchmarks and "error" not in benchmarks:
        lines.extend([
            "",
            "-" * 60,
            "BENCHMARK COMPARISON",
            "-" * 60,
            f"Bot Return:          {benchmarks['bot_return_pct']}%",
            f"Do Nothing:          {benchmarks['do_nothing_return_pct']}% {'BEAT' if benchmarks.get('beats_do_nothing') else 'LOST'}",
        ])
        if "btc_hold_return_pct" in benchmarks:
            lines.append(
                f"Hold BTC:            {benchmarks['btc_hold_return_pct']}% {'BEAT' if benchmarks.get('beats_btc_hold') else 'LOST'}"
            )
        if "eth_hold_return_pct" in benchmarks:
            lines.append(
                f"Hold ETH:            {benchmarks['eth_hold_return_pct']}% {'BEAT' if benchmarks.get('beats_eth_hold') else 'LOST'}"
            )

    lines.append("=" * 60)
    return "\n".join(lines)
