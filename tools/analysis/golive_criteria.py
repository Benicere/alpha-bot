"""
Deriva los criterios de go-live DE LOS DATOS, no de numeros magicos.

Por que existe (10/06/2026): el proyecto tenia TRES versiones contradictorias
de los criterios (30 vs 150 trades, DD < 12/15/18%) y ninguna venia de un
calculo. Este script responde con estadistica las tres preguntas que definen
el checklist:

  1. ¿CUANTOS TRADES hacen falta para que un PF medido sea evidencia y no
     ruido? Se construye un pool NULO (los mismos trades del backtest con los
     ganadores re-escalados para que el PF verdadero sea exactamente 1.0) y se
     busca el minimo n tal que P(PF_medido >= umbral | estrategia SIN edge)
     <= 5%. O sea: si el bot pasa el umbral con ese n, hay <5% de chances de
     que sea una estrategia muerta con suerte.
  2. ¿QUE EDGE por trade es distinguible de cero? El percentil 95 de la
     distribucion del edge medido bajo el pool nulo, al n derivado en (1).
  3. ¿QUE MaxDD es "normal" y cual es alarma? Percentiles de la distribucion
     de max drawdown del Monte Carlo modo bloque (sizing real) al horizonte
     de paper derivado de (1). El umbral de alarma se fija en el P90: solo el
     10% de los recorridos sanos lo superan.

Ademas reporta la POTENCIA: con el pool real (con edge), que probabilidad hay
de pasar el umbral al n derivado — para saber si el examen es aprobable.

Config: lee sweep_best.yaml (la config que va a operar el bot) y la whitelist,
igual que el Monte Carlo. Re-correr despues de cada sweep trimestral.

Uso:
    .venv/Scripts/python.exe -m tools.analysis.golive_criteria
    .venv/Scripts/python.exe -m tools.analysis.golive_criteria --pf-threshold 1.3
"""

from src.utils.compat import patch_event_loop
patch_event_loop()

import argparse
import asyncio
import logging

import numpy as np

from src import db
from src.config import load_config
from src.utils.logging import setup_logging
from tools.analysis.monte_carlo import (
    _load_trades_from_backtest,
    simulate_block_equity_curves,
    compute_max_drawdown,
)

log = logging.getLogger("alpha_bot.golive_criteria")

CANDIDATE_NS = [20, 30, 40, 50, 60, 80, 100, 120, 150, 200]
BOOTSTRAP_RUNS = 20_000


def _pf(net_pnl: np.ndarray) -> float:
    gp = net_pnl[net_pnl > 0].sum()
    gl = abs(net_pnl[net_pnl <= 0].sum())
    if gl == 0:
        return 10.0 if gp > 0 else 0.0
    return float(gp / gl)


def build_null_pool(net_pnl: np.ndarray) -> np.ndarray:
    """
    Re-escala los ganadores para que el pool tenga PF exactamente 1.0.

    Mantiene la FORMA de la distribucion real (asimetria, colas, win rate);
    solo le quita el edge. Es el contrafactico honesto de "misma estrategia,
    sin ventaja".
    """
    pool = net_pnl.copy()
    gp = pool[pool > 0].sum()
    gl = abs(pool[pool <= 0].sum())
    if gp <= 0 or gl <= 0:
        raise ValueError("El pool necesita ganadores y perdedores para construir el nulo")
    pool[pool > 0] *= gl / gp
    return pool


def p_pass_at_n(pool: np.ndarray, n: int, pf_threshold: float,
                rng: np.random.Generator, runs: int = BOOTSTRAP_RUNS) -> float:
    """P(PF medido >= pf_threshold) muestreando n trades con reposicion del pool."""
    samples = rng.choice(pool, size=(runs, n), replace=True)
    gp = np.where(samples > 0, samples, 0.0).sum(axis=1)
    gl = np.abs(np.where(samples <= 0, samples, 0.0).sum(axis=1))
    with np.errstate(divide="ignore", invalid="ignore"):
        pfs = np.where(gl > 0, gp / gl, np.where(gp > 0, 10.0, 0.0))
    return float((pfs >= pf_threshold).mean())


def edge_p95_null(null_pool: np.ndarray, n: int, stake: float,
                  rng: np.random.Generator, runs: int = BOOTSTRAP_RUNS) -> float:
    """P95 del edge %-por-trade medido bajo el pool nulo con n trades."""
    samples = rng.choice(null_pool, size=(runs, n), replace=True)
    edges_pct = samples.mean(axis=1) / stake * 100.0
    return float(np.percentile(edges_pct, 95))


async def main():
    parser = argparse.ArgumentParser(description="Deriva criterios de go-live de los datos")
    parser.add_argument("--pf-threshold", type=float, default=1.3,
                        help="Umbral de PF que el paper debe superar (default 1.3)")
    parser.add_argument("--alpha", type=float, default=0.05,
                        help="Probabilidad maxima de falso positivo aceptada (default 0.05)")
    parser.add_argument("--seed", type=int, default=42)
    args = parser.parse_args()

    setup_logging("INFO")
    cfg = load_config()
    await db.init_pool(cfg)
    try:
        trades = await _load_trades_from_backtest(cfg)
    finally:
        await db.close_pool()

    if trades.empty:
        print("ERROR: el backtest no produjo trades.")
        return

    # Pool real (neto de fees — convencion backtest: pnl bruto, fees aparte)
    net = (trades["pnl_usd"] - trades["fees_usd"]).to_numpy(dtype=np.float64)
    stake = 200.0  # stake fijo del backtest
    span_days = (trades["exit_time"].max() - trades["entry_time"].min()).days
    trades_per_month = len(net) / max(span_days / 30.44, 0.1)
    pf_real = _pf(net)

    rng = np.random.default_rng(args.seed)
    null_pool = build_null_pool(net)

    print("=" * 72)
    print("CRITERIOS DE GO-LIVE DERIVADOS DE LOS DATOS")
    print("=" * 72)
    print(f"Pool: {len(net):,} trades | PF real {pf_real:.2f} | "
          f"{trades_per_month:.1f} trades/mes | umbral PF {args.pf_threshold} | alpha {args.alpha}")
    print()
    print(f"{'n trades':>9} {'P(falso positivo)':>19} {'P(aprobar con edge real)':>26}")
    n_star = None
    for n in CANDIDATE_NS:
        p_false = p_pass_at_n(null_pool, n, args.pf_threshold, rng)
        p_power = p_pass_at_n(net, n, args.pf_threshold, rng)
        marker = ""
        if n_star is None and p_false <= args.alpha:
            n_star = n
            marker = "  <-- minimo n con falso positivo <= alpha"
        print(f"{n:>9} {p_false:>18.1%} {p_power:>25.1%}{marker}")

    if n_star is None:
        print("\nNINGUN n del rango baja el falso positivo a alpha — el umbral de PF "
              "es demasiado blando para esta distribucion. Subir umbral o ampliar rango.")
        return

    months_needed = n_star / trades_per_month
    edge_floor = edge_p95_null(null_pool, n_star, stake, rng)

    # MaxDD: distribucion del Monte Carlo modo bloque al horizonte del examen
    trade_records = [
        {
            "entry_time": t["entry_time"], "exit_time": t["exit_time"],
            "pnl_pct": t["pnl_pct"] / 100.0,
            "fees_frac": (t["fees_usd"] / stake) if t.get("fees_usd") else 0.0,
            "symbol": t["symbol"],
        }
        for _, t in trades.sort_values("entry_time").iterrows()
    ]
    horizon_days = months_needed * 30.44
    curves = simulate_block_equity_curves(
        trades=trade_records,
        initial_capital=float(cfg["paper_trading"]["initial_balance"]),
        max_position_pct=float(cfg["risk"]["max_position_pct"]),
        max_open_positions=int(cfg["risk"]["max_open_positions"]),
        block_days=14.0,
        n_runs=5000,
        horizon_days=horizon_days,
        seed=args.seed,
    )
    dds = compute_max_drawdown(curves) * 100
    dd_p50, dd_p90, dd_p95 = (float(np.percentile(dds, p)) for p in (50, 90, 95))

    print()
    print("-" * 72)
    print("CRITERIOS RESULTANTES (pegar en docs y report.py):")
    print("-" * 72)
    print(f"  1. Trades cerrados      >= {n_star}   "
          f"(~{months_needed:.1f} meses al ritmo de {trades_per_month:.0f} trades/mes)")
    print(f"  2. Profit Factor (neto) >  {args.pf_threshold}   "
          f"(con n={n_star}, una estrategia SIN edge pasa esto <{args.alpha:.0%} de las veces)")
    print(f"  3. Edge por trade       >  {edge_floor:.2f}%  "
          f"(P95 del edge medible por puro ruido con n={n_star})")
    print(f"  4. Max drawdown paper   <  {dd_p90:.0f}%   "
          f"(P90 del MC modo bloque al horizonte del examen; mediana {dd_p50:.1f}%, P95 {dd_p95:.1f}%)")
    print("  5. Circuit breaker      18% se mantiene como freno duro (no es criterio de examen)")
    print()
    print("Potencia del examen: con el edge real del backtest, la probabilidad de")
    print(f"aprobar PF>{args.pf_threshold} con n={n_star} es "
          f"{p_pass_at_n(net, n_star, args.pf_threshold, rng):.0%}. Si es baja (<60%), el examen")
    print("es casi inaprobable aun con edge — considerar mas trades o umbral menor.")
    print("=" * 72)


if __name__ == "__main__":
    asyncio.run(main())
