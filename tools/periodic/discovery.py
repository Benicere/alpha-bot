"""
Quarterly Pair Discovery — run every 2-3 months to refresh the whitelist.

This script is the ONLY place where new pairs are evaluated for trading.
The normal collector only collects data for the current whitelist.
This script handles the discovery of candidates outside the whitelist.

What it does:
1. Fetches top N pairs by volume from Binance Futures
2. Filters out non-crypto, blacklisted, and pairs without 90+ days of history
3. Backfills historical data for any new candidates not yet in DB
4. Runs pair ranking (bull + bear validation) with the current best sweep config
5. Prints a ranked list of candidates with their stats

You then manually review the output, decide which pairs to add to config.yaml
whitelist, and restart the bot. That's it.

Usage:
    .venv/Scripts/python.exe -m tools.periodic.discovery             # Top 30 candidates
    .venv/Scripts/python.exe -m tools.periodic.discovery --count 50  # Top 50 candidates
"""

from src.utils.compat import patch_event_loop
patch_event_loop()

import argparse
import asyncio
import logging

import pandas as pd

from src.config import load_config
from src.utils.logging import setup_logging
from src import db, pairs
from src.collector.pairs import fetch_top_pairs
from src.collector.funding import backfill_funding
from src.collector.candles import backfill_candles
from src.backtest.engine import BacktestConfig, _simulate_trades, preprocess_candles
from src.signals.funding_rate import compute_funding_signals_backtest
import ccxt.async_support as ccxt

log = logging.getLogger("alpha_bot.discovery")

MIN_TRADES_BOTH_REGIMES = 10
MIN_PF_BOTH_REGIMES = 1.3


async def main():
    parser = argparse.ArgumentParser(description="Quarterly pair discovery")
    parser.add_argument("--count", type=int, default=30, help="Top N pairs to evaluate (default: 30)")
    parser.add_argument("--no-backfill", action="store_true", help="Skip backfill (use existing data only)")
    args = parser.parse_args()

    cfg = load_config()
    setup_logging("INFO")
    await db.init_pool(cfg)

    current_whitelist = pairs.whitelist()
    print(f"Current whitelist: {len(current_whitelist)} pairs")
    print(f"Evaluating top {args.count} candidates from Binance Futures...\n")

    # Step 1: Discover candidates (applies all filters: non-crypto, blacklist, history)
    candidates = await fetch_top_pairs(
        count=args.count,
        min_volume_usd=cfg["data"]["min_daily_volume_usd"],
    )

    new_pairs = [p for p in candidates if p not in current_whitelist]
    print(f"Candidates after filters: {len(candidates)}")
    print(f"  Already in whitelist: {len(candidates) - len(new_pairs)}")
    print(f"  New candidates to evaluate: {len(new_pairs)}")

    if new_pairs and not args.no_backfill:
        print(f"\nBackfilling historical data for {len(new_pairs)} new candidates...")
        exchange = ccxt.binance({"options": {"defaultType": "future"}})
        await exchange.load_markets()
        try:
            await backfill_funding(new_pairs, days=cfg["data"]["funding_backfill_days"], exchange=exchange)
            await backfill_candles(new_pairs, timeframe="1h", days=cfg["data"]["funding_backfill_days"], exchange=exchange)
        finally:
            await exchange.close()
        print("Backfill complete.\n")

    # Step 2: Load best sweep config — SOLO de la ultima corrida. sweep_results
    # es acumulativa y los sweeps viejos (look-ahead bias, fees 0.04%) tienen
    # scores inflados: un ORDER BY score global evaluaba candidatos con una
    # config de un sweep ya descartado.
    best_row = await db.fetch_one(
        "SELECT * FROM sweep_results "
        "WHERE run_time = (SELECT MAX(run_time) FROM sweep_results) "
        "ORDER BY score DESC LIMIT 1"
    )
    if not best_row:
        print("ERROR: No sweep results. Run `python -m tools.periodic.sweep` first.")
        return

    # long_only no vive en sweep_results: lo tomamos de la config del bot vivo
    # para que los candidatos se evaluen con la estrategia que van a operar.
    long_only = cfg["signals"]["funding_rate"].get("long_only", False)
    lookback = best_row.get("lookback_readings") or 3

    config = BacktestConfig(
        stake_amount=200.0,
        max_open_positions=2,
        stop_loss_pct=best_row["stop_loss_pct"],
        take_profit_pct=best_row["take_profit_pct"],
        max_hold_hours=best_row["max_hold_hours"],
        min_hold_hours=best_row["min_hold_hours"],
        lookback_readings=lookback,
        percentile_long=best_row["percentile_long"],
        percentile_short=best_row["percentile_short"],
    )
    print(f"Using sweep config: P{config.percentile_long:.0f}/P{config.percentile_short:.0f} "
          f"lb{lookback} SL={config.stop_loss_pct}% TP={config.take_profit_pct}% "
          f"Hold={config.min_hold_hours}-{config.max_hold_hours}h long_only={long_only}\n")

    # Step 3: Load data and run backtest on all candidates
    all_pairs = candidates  # includes whitelist pairs for comparison
    funding_rows = await db.fetch_all(
        "SELECT symbol, timestamp, rate FROM funding_rates "
        "WHERE symbol = ANY(%s) ORDER BY symbol, timestamp",
        (all_pairs,),
    )
    funding_df = pd.DataFrame(funding_rows)
    if funding_df.empty:
        print("No funding data found.")
        return
    funding_df["timestamp"] = pd.to_datetime(funding_df["timestamp"], utc=True)

    # Cargar candles de TODOS los pares + BTC en una sola query (BTC siempre
    # incluido aunque no este en all_pairs, lo necesitamos para clasificar
    # regimen bull/bear).
    btc_symbol = "BTC/USDT:USDT"
    candles_pairs = list(set(all_pairs) | {btc_symbol})
    candle_rows = await db.fetch_all(
        "SELECT symbol, timestamp, open, high, low, close, volume "
        "FROM candles WHERE timeframe = '1h' AND symbol = ANY(%s) "
        "ORDER BY symbol, timestamp",
        (candles_pairs,),
    )
    if not candle_rows:
        print("ERROR: No candle data found for any pair. Run backfill first.")
        return
    candles_df = pd.DataFrame(candle_rows)
    candles_df["timestamp"] = pd.to_datetime(candles_df["timestamp"], utc=True)
    print(f"Loaded {len(candles_df):,} candle rows ({candles_df['symbol'].nunique()} symbols)")

    signals = compute_funding_signals_backtest(
        funding_df,
        lookback_readings=config.lookback_readings,
        percentile_long=config.percentile_long,
        percentile_short=config.percentile_short,
        long_only=long_only,
    )
    print(f"Generated {len(signals)} signals across {len({s['symbol'] for s in signals})} symbols")

    candle_arrays = preprocess_candles(candles_df)

    # Clasificacion de regimen bull/bear via BTC SMA-200.
    # Usamos numpy searchsorted para buscar el regimen de cualquier timestamp
    # en O(log N) en vez de O(N) por trade.
    import numpy as np
    btc = candles_df[candles_df["symbol"] == btc_symbol].copy().sort_values("timestamp")
    if btc.empty:
        print(f"ERROR: No {btc_symbol} candles found — needed for regime classification.")
        return
    btc["sma200"] = btc["close"].rolling(200, min_periods=50).mean()
    btc["regime"] = np.where(btc["close"] >= btc["sma200"], "BULL", "BEAR")
    regime_timestamps = btc["timestamp"].values.astype("datetime64[ns]")
    regime_values = btc["regime"].values

    def get_regime(ts: pd.Timestamp) -> str:
        """Devuelve BULL/BEAR/UNKNOWN para un timestamp. O(log N) via searchsorted.

        Los callers siempre pasan timestamps con tz=UTC (linea 179-180).
        Convertimos a naive UTC para comparar con regime_timestamps que es
        datetime64[ns] sin tz.
        """
        ts_naive = ts.tz_localize(None) if ts.tzinfo else ts
        ts64 = np.datetime64(ts_naive)
        idx = np.searchsorted(regime_timestamps, ts64, side="right") - 1
        if idx < 0:
            return "UNKNOWN"
        return regime_values[idx]

    results = []
    for sym in all_pairs:
        sym_signals = [s for s in signals if s["symbol"] == sym]
        if len(sym_signals) < 5:
            continue
        if sym not in candle_arrays:
            continue
        trades = _simulate_trades(sym_signals, candle_arrays, config)
        if not trades:
            continue

        bull_trades = [t for t in trades if get_regime(pd.Timestamp(t["entry_time"], tz="UTC")) == "BULL"]
        bear_trades = [t for t in trades if get_regime(pd.Timestamp(t["entry_time"], tz="UTC")) == "BEAR"]

        def stats(trade_list):
            if not trade_list:
                return None
            wins = sum(1 for t in trade_list if t["pnl_usd"] > 0)
            gp = sum(t["pnl_usd"] for t in trade_list if t["pnl_usd"] > 0)
            gl = abs(sum(t["pnl_usd"] for t in trade_list if t["pnl_usd"] < 0))
            return {
                "trades": len(trade_list),
                "pf": round(gp / gl, 2) if gl > 0 else 999.0,
                "wr": round(wins / len(trade_list) * 100, 1),
            }

        s_all = stats(trades)
        s_bull = stats(bull_trades)
        s_bear = stats(bear_trades)

        if not s_bull or not s_bear:
            continue
        if s_bull["trades"] < MIN_TRADES_BOTH_REGIMES or s_bear["trades"] < MIN_TRADES_BOTH_REGIMES:
            continue
        if s_bull["pf"] < MIN_PF_BOTH_REGIMES or s_bear["pf"] < MIN_PF_BOTH_REGIMES:
            continue

        score = round((2 * s_bull["pf"] * s_bear["pf"]) / (s_bull["pf"] + s_bear["pf"]), 2)
        results.append({
            "symbol": sym,
            "score": score,
            "pf": s_all["pf"],
            "trades": s_all["trades"],
            "wr": s_all["wr"],
            "bull_pf": s_bull["pf"],
            "bull_trades": s_bull["trades"],
            "bear_pf": s_bear["pf"],
            "bear_trades": s_bear["trades"],
            "in_whitelist": sym in current_whitelist,
        })

    results.sort(key=lambda r: r["score"], reverse=True)

    print("=" * 100)
    print("DISCOVERY RESULTS — Pairs passing bull+bear validation")
    print("=" * 100)
    print(f"{'#':>3} {'Symbol':<22} {'Score':>6} {'PF':>6} {'Trades':>7} {'WR%':>5} "
          f"{'Bull_PF':>8} {'B_Trd':>6} {'Bear_PF':>8} {'B_Trd':>6} {'Status':<12}")
    print("-" * 100)

    for i, r in enumerate(results, 1):
        status = "WHITELIST" if r["in_whitelist"] else "** NEW **"
        print(f"{i:>3} {r['symbol']:<22} {r['score']:>6.2f} {r['pf']:>6.2f} {r['trades']:>7} "
              f"{r['wr']:>5.1f} {r['bull_pf']:>8.2f} {r['bull_trades']:>6} "
              f"{r['bear_pf']:>8.2f} {r['bear_trades']:>6} {status:<12}")

    new_approved = [r for r in results if not r["in_whitelist"]]
    if new_approved:
        print(f"\n{'=' * 60}")
        print("NEW PAIRS TO CONSIDER ADDING TO WHITELIST:")
        print("(Review manually before adding — backtest is not a guarantee)")
        print()
        for r in new_approved:
            print(f"    - \"{r['symbol']}\"    # Score={r['score']} Bull_PF={r['bull_pf']} Bear_PF={r['bear_pf']} Trades={r['trades']}")
    else:
        print("\nNo new pairs passed validation. Current whitelist is still optimal.")

    print(f"\nFull results: {len(results)} pairs passed validation out of {len(all_pairs)} candidates.")


if __name__ == "__main__":
    asyncio.run(main())
