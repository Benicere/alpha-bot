"""
Generacion del resumen diario que se envia por Telegram al cambiar de dia UTC.

Se separa del exit_loop porque es una query especifica con su propio formato:
ayuda a mantener el exit_loop legible y facilita evolucionar el resumen sin
tocar el ciclo de exits.
"""

from src import db


async def build_daily_summary(portfolio, executor, cfg) -> dict:
    """
    Calcula los numeros de "ayer UTC" para el resumen diario.

    Devuelve un dict con: equity, daily_pnl, trades_today, wins_today,
    win_rate, profit_factor, open_positions, drawdown_pct.

    "today" en el nombre se refiere al dia que recien termino (desde el punto
    de vista del bot al cruzar medianoche UTC).
    """
    equity = await portfolio.get_equity(executor)
    open_trades = await executor.get_open_trades()
    is_paper = cfg["paper_trading"]["enabled"]

    # CONVENCION DE PNL (verificada 10/06/2026 contra trades reales del VPS):
    # en la tabla `trades` del bot vivo, pnl_usd YA es neto de fees — el executor
    # guarda `stake * pnl_pct - total_fees` (executor.close_position). Restarle
    # fees_usd otra vez los descontaba DOS veces: el resumen subreportaba el PnL
    # diario y un trade neto +$0.10 con fees $0.40 aparecia como perdedor.
    # (El "fix" del 29/05 que metio `pnl_usd - fees_usd` asumia la convencion del
    # BACKTEST, donde pnl_usd es bruto. Son convenciones distintas: backtest=bruto,
    # tabla trades del bot vivo=neto.)
    stats = await db.fetch_required(
        """
        SELECT
            COUNT(*) as trades_today,
            COUNT(*) FILTER (WHERE pnl_usd > 0) as wins_today,
            COALESCE(SUM(pnl_usd), 0) as daily_pnl,
            COALESCE(SUM(CASE WHEN pnl_usd > 0 THEN pnl_usd ELSE 0 END), 0) as gross_profit,
            COALESCE(SUM(CASE WHEN pnl_usd < 0 THEN ABS(pnl_usd) ELSE 0 END), 0) as gross_loss
        FROM trades
        WHERE exit_time IS NOT NULL
          AND is_paper = %s
          AND DATE(exit_time AT TIME ZONE 'UTC') = CURRENT_DATE - INTERVAL '1 day'
        """,
        (is_paper,),
    )

    drawdown = (
        (portfolio.peak_equity - equity) / portfolio.peak_equity * 100
        if portfolio.peak_equity > 0 else 0
    )

    profit_factor = None
    if stats["gross_loss"] > 0:
        profit_factor = round(stats["gross_profit"] / stats["gross_loss"], 2)

    win_rate = (
        round(stats["wins_today"] / stats["trades_today"] * 100, 1)
        if stats["trades_today"] > 0 else 0
    )

    return {
        "equity": round(equity, 2),
        "daily_pnl": round(float(stats["daily_pnl"]), 2),
        "trades_today": stats["trades_today"],
        "wins_today": stats["wins_today"],
        "win_rate": win_rate,
        "profit_factor": profit_factor,
        "open_positions": len(open_trades),
        "drawdown_pct": round(drawdown, 2),
    }
