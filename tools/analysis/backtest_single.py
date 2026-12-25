"""
Backtest UN SOLO escenario sobre los datos historicos. Sandbox de prueba manual.

Pensado para tirar una idea rapida ("¿y si pruebo P5/P85 con TP=10?") y ver
como rinde. NO es backtest de produccion — para eso usar el sweep.

Tres formas de configurar los parametros (en orden de prioridad):
1. Flags CLI explicitos (--p-long, --sl, etc.).
2. --from-sweep-table → toma el top de la tabla sweep_results.
3. Defaults hardcodeados abajo (lo que dejaste vos la ultima vez).

Cuando usar este vs otros scripts:
- backtest_single (este): para tirar ideas a mano alzada con parametros custom.
- backtest_compare_variants: comparar 3 configs distintas hardcodeadas.
- Para busqueda exhaustiva: tools/periodic/sweep.py (4500+ combos walk-forward).

Uso:
    # Defaults hardcodeados
    .venv/Scripts/python.exe -m tools.analysis.backtest_single

    # Probar P5/P85 con TP=10, resto defaults
    .venv/Scripts/python.exe -m tools.analysis.backtest_single --p-long 5 --p-short 85 --tp 10

    # Override completo
    .venv/Scripts/python.exe -m tools.analysis.backtest_single \\
        --p-long 5 --p-short 85 --sl 1.5 --tp 10 --max-hold 24 --min-hold 4

    # Usar el top del ultimo sweep
    .venv/Scripts/python.exe -m tools.analysis.backtest_single --from-sweep-table

Salida:
- Por default: solo imprime el report en consola (sandbox = ver y olvidar).
- Con --save-csv: ademas guarda backtest_trades.csv en la raiz.
"""

from src.utils.compat import patch_event_loop
patch_event_loop()

import argparse
import asyncio
import pandas as pd

from src.config import load_config
from src.utils.logging import setup_logging
from src import db
from src.backtest.engine import run_backtest, BacktestConfig


# Defaults hardcodeados — modificar a mano cuando quieras un sandbox base distinto.
DEFAULT_P_LONG = 10.0
DEFAULT_P_SHORT = 90.0
DEFAULT_SL = 2.0
DEFAULT_TP = 4.0
DEFAULT_MAX_HOLD = 48.0
DEFAULT_MIN_HOLD = 4.0
DEFAULT_INITIAL_CAPITAL = 1000.0
DEFAULT_STAKE = 200.0
DEFAULT_MAX_OPEN = 2


async def main():
    parser = argparse.ArgumentParser(
        description="Backtest single config — sandbox de prueba manual.",
        formatter_class=argparse.ArgumentDefaultsHelpFormatter,
    )
    parser.add_argument("--p-long", type=float, default=DEFAULT_P_LONG,
                        help="percentile_long (umbral para LONG)")
    parser.add_argument("--p-short", type=float, default=DEFAULT_P_SHORT,
                        help="percentile_short (umbral para SHORT)")
    parser.add_argument("--sl", type=float, default=DEFAULT_SL,
                        help="stop_loss_pct (%%)")
    parser.add_argument("--tp", type=float, default=DEFAULT_TP,
                        help="take_profit_pct (%%)")
    parser.add_argument("--max-hold", type=float, default=DEFAULT_MAX_HOLD,
                        help="max_hold_hours (horas)")
    parser.add_argument("--min-hold", type=float, default=DEFAULT_MIN_HOLD,
                        help="min_hold_hours (horas)")
    parser.add_argument("--initial-capital", type=float, default=DEFAULT_INITIAL_CAPITAL,
                        help="capital inicial")
    parser.add_argument("--stake", type=float, default=DEFAULT_STAKE,
                        help="stake fijo por trade")
    parser.add_argument("--max-open", type=int, default=DEFAULT_MAX_OPEN,
                        help="max posiciones abiertas simultaneas")
    parser.add_argument(
        "--from-sweep-table", action="store_true",
        help="Usar config del top de sweep_results (override de todos los flags individuales).",
    )
    parser.add_argument(
        "--save-csv", action="store_true",
        help="Guardar trades en backtest_trades.csv. Por default NO guarda (sandbox = ver y olvidar).",
    )
    args = parser.parse_args()

    cfg = load_config()
    setup_logging("INFO")
    await db.init_pool(cfg)

    try:
        # Load funding rates from DB
        print("Loading funding rates...")
        funding_rows = await db.fetch_all(
            "SELECT symbol, timestamp, rate FROM funding_rates ORDER BY symbol, timestamp"
        )
        funding_df = pd.DataFrame(funding_rows)
        funding_df["timestamp"] = pd.to_datetime(funding_df["timestamp"], utc=True)
        print(f"  Loaded {len(funding_df)} funding rate records")
        print(f"  Pairs: {funding_df['symbol'].nunique()}")
        print(f"  Range: {funding_df['timestamp'].min()} to {funding_df['timestamp'].max()}")

        # Load candles from DB
        print("\nLoading candles...")
        candle_rows = await db.fetch_all(
            "SELECT symbol, timestamp, open, high, low, close, volume FROM candles "
            "WHERE timeframe = '1h' ORDER BY symbol, timestamp"
        )
        candles_df = pd.DataFrame(candle_rows)
        candles_df["timestamp"] = pd.to_datetime(candles_df["timestamp"], utc=True)
        print(f"  Loaded {len(candles_df)} candle records")

        # Determinar config: --from-sweep-table tiene prioridad, sino usar los flags
        # individuales (que vienen con defaults si no se pasan).
        if args.from_sweep_table:
            # Solo la ultima corrida: la tabla es acumulativa y los sweeps
            # viejos (look-ahead bias) tienen scores inflados.
            best = await db.fetch_one(
                "SELECT * FROM sweep_results "
                "WHERE run_time = (SELECT MAX(run_time) FROM sweep_results) "
                "ORDER BY score DESC LIMIT 1"
            )
            if not best:
                print("ERROR: no hay filas en sweep_results")
                return
            config = BacktestConfig(
                initial_capital=args.initial_capital,
                stake_amount=args.stake,
                max_open_positions=args.max_open,
                stop_loss_pct=best["stop_loss_pct"],
                take_profit_pct=best["take_profit_pct"],
                max_hold_hours=best["max_hold_hours"],
                min_hold_hours=best["min_hold_hours"],
                lookback_readings=best.get("lookback_readings") or 3,
                percentile_long=best["percentile_long"],
                percentile_short=best["percentile_short"],
            )
            source = "top de la ultima corrida de sweep_results"
        else:
            config = BacktestConfig(
                initial_capital=args.initial_capital,
                stake_amount=args.stake,
                max_open_positions=args.max_open,
                stop_loss_pct=args.sl,
                take_profit_pct=args.tp,
                max_hold_hours=args.max_hold,
                min_hold_hours=args.min_hold,
                lookback_readings=3,
                percentile_long=args.p_long,
                percentile_short=args.p_short,
            )
            source = "flags CLI / defaults"

        print("\n" + "=" * 60)
        print("RUNNING BACKTEST: Funding Rate Mean Reversion")
        print(f"Config source: {source}")
        print(f"  P_long={config.percentile_long:.0f}  P_short={config.percentile_short:.0f}")
        print(f"  SL={config.stop_loss_pct}%  TP={config.take_profit_pct}%")
        print(f"  Hold: {config.min_hold_hours}h - {config.max_hold_hours}h")
        print(f"  Capital=${config.initial_capital}  Stake=${config.stake_amount}  MaxOpen={config.max_open_positions}")
        print("=" * 60)

        result = run_backtest(funding_df, candles_df, config)

        # Print report
        print("\n" + result["report"])

        # Save trades to CSV solo si el usuario lo pide explicitamente (--save-csv).
        # Default = sandbox de visualizacion, no guarda nada.
        if args.save_csv and not result["trades"].empty:
            result["trades"].to_csv("backtest_trades.csv", index=False)
            print("\nTrades saved to backtest_trades.csv")

    finally:
        await db.close_pool()


if __name__ == "__main__":
    asyncio.run(main())
