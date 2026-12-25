"""
Monte Carlo + Risk of Ruin sobre los trades del backtest.

DOS MODOS (el default es 'block', el correcto para este bot):

1. MODO BLOCK (default, --mode block) — bootstrap por BLOQUES temporales.
   Samplea ventanas contiguas de tiempo del historial real, con TODOS los trades
   que ocurrieron en esa ventana en su orden y solapamiento originales. Despues
   aplica el sizing REAL del bot: cada trade abierto usa min(cash/slots_libres,
   cap*equity), respetando max_open_positions. Esto PRESERVA dos cosas que el modo
   trade-level rompe:
     - Clustering de perdidas: las rachas de SL (CRV/AAVE de mayo) vienen juntas.
     - Concurrencia de posiciones: hasta N trades abiertos a la vez = exposicion
       simultanea real. Con 3 slots x 33% el bot puede tener ~99% del equity
       expuesto cuando todo cae junto; el modo trade-level es ciego a eso.
   Es el unico modo que responde de verdad "2 vs 3 slots" y "cuanto DD real".

2. MODO TRADE (--mode trade) — bootstrap de trades sueltos (el viejo).
   Samplea PnLs individuales al azar y los aplica secuencialmente (1 posicion por
   vez) con compounding sobre stake_pct. NO modela concurrencia ni clustering.
   Subestima el drawdown por partida doble. Se conserva solo como referencia/cota
   optimista y porque los tests unitarios validan sus funciones puras.

Por que sirve:
- El PF y el max_dd del backtest son una sola realizacion historica. Monte Carlo
  muestra el rango de "que hubiera pasado" en universos paralelos.
- Risk of Ruin: "con esta estrategia y este sizing, cual es la probabilidad de que
  el capital toque -X% en algun momento del recorrido."

Asuncion clave (ambos modos):
- Re-muestrea historia existente. Asume que el futuro viene de la misma
  distribucion. Si el regimen cambia drasticamente, subestima el riesgo. El modo
  block mitiga esto preservando estructura temporal, pero no la elimina.

Uso:
    .venv/Scripts/python.exe -m tools.analysis.monte_carlo
    .venv/Scripts/python.exe -m tools.analysis.monte_carlo --mode trade   # viejo
    .venv/Scripts/python.exe -m tools.analysis.monte_carlo --runs 50000 --ruin-pct 30

Salida: imprime el reporte en consola.
"""

from src.utils.compat import patch_event_loop
patch_event_loop()

import argparse
import asyncio
import logging

import numpy as np
import pandas as pd

from src import db, pairs
from src.config import load_config
from src.utils.logging import setup_logging
from src.backtest.engine import BacktestConfig, _simulate_trades
from src.signals.funding_rate import compute_funding_signals_backtest

log = logging.getLogger("alpha_bot.monte_carlo")


# --- Funciones puras (no tocan DB, no tocan red) ----------------------------

def simulate_equity_curves(
    pnl_pct: np.ndarray,
    initial_capital: float,
    stake_pct: float,
    n_runs: int,
    n_trades_per_sim: int,
    seed: int = 42,
) -> np.ndarray:
    """
    Genera N equity curves muestreando trades del pool historico.

    Estrategia: bootstrap con reposicion. Cada simulacion sortea n_trades_per_sim
    trades del pool historico (con reemplazo) y los aplica secuencialmente con
    compounding sobre stake_pct del equity. Asume que los futuros trades vendran
    de la misma distribucion que los historicos.

    Por que con reposicion y no permutacion: queremos proyectar a un horizonte
    elegido (ej: 365 trades = ~1 ano), no replicar el largo de la historia.

    Args:
        pnl_pct: array 1D con el PnL por trade en fraccion (ej: 0.08 = +8%, -0.015 = -1.5%).
        initial_capital: capital inicial en USD.
        stake_pct: fraccion del capital arriesgada por trade (ej: 0.5 = 50%).
        n_runs: cantidad de simulaciones.
        n_trades_per_sim: trades por simulacion (define el horizonte).
        seed: para reproducibilidad.

    Returns:
        array 2D shape (n_runs, n_trades_per_sim + 1) con las curvas de equity.
        La primera columna es initial_capital; las siguientes son el equity post-trade.
    """
    rng = np.random.default_rng(seed)

    # Bootstrap con reposicion: shape (n_runs, n_trades_per_sim)
    sampled = rng.choice(pnl_pct, size=(n_runs, n_trades_per_sim), replace=True)

    # Compounding sobre el stake: equity_t+1 = equity_t * (1 + pnl_pct_t * stake_pct)
    growth_factors = 1.0 + sampled * stake_pct
    cum_factors = np.cumprod(growth_factors, axis=1)

    equity_curves = np.empty((n_runs, n_trades_per_sim + 1), dtype=np.float64)
    equity_curves[:, 0] = initial_capital
    equity_curves[:, 1:] = initial_capital * cum_factors

    return equity_curves


def simulate_block_equity_curves(
    trades: list[dict],
    initial_capital: float,
    max_position_pct: float,
    max_open_positions: int,
    block_days: float,
    n_runs: int,
    horizon_days: float,
    seed: int = 42,
) -> np.ndarray:
    """
    Bootstrap por BLOQUES temporales con sizing real del bot (cap + slots).

    A diferencia de simulate_equity_curves (que samplea trades sueltos), esta
    funcion preserva la estructura temporal real: muestrea ventanas contiguas de
    `block_days` del historial, con todos los trades que ocurrieron en esa ventana
    en su orden y solapamiento originales. Sobre esa secuencia reconstruida aplica
    el position sizing real del bot:

        stake_de_un_trade = min(cash / slots_libres, max_position_pct * equity)

    respetando max_open_positions (un trade que llega con todos los slots ocupados
    se descarta, igual que en el bot vivo). El cash se descuenta al abrir y se
    devuelve (stake + pnl - fees) al cerrar. Eso modela la exposicion simultanea:
    con varios trades abiertos a la vez, una caida conjunta golpea el equity de
    verdad — cosa que el modo trade-level no puede capturar.

    Args:
        trades: lista de dicts con keys entry_time, exit_time, pnl_pct (fraccion),
            fees_frac (fees como fraccion del stake), symbol. Ordenados por entry.
        initial_capital: capital inicial USD.
        max_position_pct: cap por posicion (ej 0.33).
        max_open_positions: slots simultaneos (ej 3).
        block_days: largo de cada bloque temporal muestreado.
        n_runs: cantidad de simulaciones.
        horizon_days: dias totales a simular por run (define cuantos bloques).
        seed: reproducibilidad.

    Returns:
        array 2D (n_runs, n_steps) con la equity tomada en cada evento de
        apertura/cierre. n_steps varia por run, asi que se padea con el ultimo
        valor para que todas las curvas tengan el mismo largo (el padding no crea
        drawdown nuevo: repite el equity final).
    """
    rng = np.random.default_rng(seed)

    if not trades:
        return np.full((n_runs, 1), initial_capital, dtype=np.float64)

    # Normalizar a arrays con tiempo relativo al inicio de cada trade.
    entry_s = np.array([_to_seconds(t["entry_time"]) for t in trades], dtype=np.float64)
    exit_s = np.array([_to_seconds(t["exit_time"]) for t in trades], dtype=np.float64)
    pnl = np.array([t["pnl_pct"] for t in trades], dtype=np.float64)
    fees = np.array([t.get("fees_frac", 0.0) for t in trades], dtype=np.float64)

    t0, t1 = entry_s.min(), entry_s.max()
    block_s = block_days * 86400.0
    horizon_s = horizon_days * 86400.0
    n_blocks = max(int(np.ceil(horizon_s / block_s)), 1)

    # Indices de inicio posibles para los bloques (cualquier punto del historial
    # donde quepa un bloque entero).
    max_start = max(t1 - block_s, t0)

    curves = []
    for _ in range(n_runs):
        # Construir la secuencia de trades de este run concatenando bloques.
        seq_pnl = []
        seq_fees = []
        seq_rel_entry = []   # tiempo de apertura relativo al inicio del run
        seq_rel_exit = []
        cursor = 0.0
        for _b in range(n_blocks):
            bstart = rng.uniform(t0, max_start) if max_start > t0 else t0
            bend = bstart + block_s
            in_block = (entry_s >= bstart) & (entry_s < bend)
            idx = np.nonzero(in_block)[0]
            for i in idx:
                seq_pnl.append(pnl[i])
                seq_fees.append(fees[i])
                seq_rel_entry.append(cursor + (entry_s[i] - bstart))
                seq_rel_exit.append(cursor + (exit_s[i] - bstart))
            cursor += block_s

        if not seq_pnl:
            curves.append(np.array([initial_capital], dtype=np.float64))
            continue

        curve = _run_sized_sequence(
            np.array(seq_pnl), np.array(seq_fees),
            np.array(seq_rel_entry), np.array(seq_rel_exit),
            initial_capital, max_position_pct, max_open_positions,
        )
        curves.append(curve)

    # Padear todas las curvas al largo maximo repitiendo el ultimo equity.
    max_len = max(len(c) for c in curves)
    out = np.empty((n_runs, max_len), dtype=np.float64)
    for r, c in enumerate(curves):
        out[r, :len(c)] = c
        out[r, len(c):] = c[-1]
    return out


def _run_sized_sequence(
    pnl: np.ndarray,
    fees: np.ndarray,
    rel_entry: np.ndarray,
    rel_exit: np.ndarray,
    initial_capital: float,
    max_position_pct: float,
    max_open_positions: int,
) -> np.ndarray:
    """
    Aplica el sizing real del bot a una secuencia de trades con tiempos de
    apertura/cierre relativos. Devuelve la equity en cada evento.

    Procesa eventos (apertura/cierre) en orden cronologico. En cada apertura:
      - si hay slot libre: stake = min(cash/slots_libres, cap*equity); descuenta cash.
      - si no hay slot: el trade se descarta (igual que el bot real cuando max_open).
    En cada cierre: devuelve stake + pnl_neto al cash.
    equity = cash + suma de stakes abiertos (+ pnl no realizado, aproximado al cierre).

    Esto replica compute_stake() de src/execution/risk/__init__.py.
    """
    order = np.argsort(rel_entry, kind="stable")
    # Eventos: (tiempo, tipo, idx). tipo 0 = apertura, 1 = cierre.
    events = []
    for i in order:
        events.append((rel_entry[i], 0, int(i)))
        events.append((rel_exit[i], 1, int(i)))
    events.sort(key=lambda e: (e[0], e[1]))  # cierres antes que aperturas al mismo t

    cash = initial_capital
    open_stake = {}     # idx -> stake comprometido
    equity_points = [initial_capital]

    for _t, kind, i in events:
        if kind == 1:  # cierre
            if i not in open_stake:
                continue
            stake = open_stake.pop(i)
            pnl_net = stake * (pnl[i] - fees[i])
            cash += stake + pnl_net
        else:  # apertura
            free_slots = max_open_positions - len(open_stake)
            if free_slots <= 0:
                continue
            equity = cash + sum(open_stake.values())
            stake = min(cash / free_slots, max_position_pct * equity)
            if stake < 10.0:   # mismo umbral minimo que exit_loop.py
                continue
            cash -= stake
            open_stake[i] = stake
        equity = cash + sum(open_stake.values())
        equity_points.append(equity)

    return np.array(equity_points, dtype=np.float64)


def _to_seconds(ts) -> float:
    """Convierte un timestamp (pd.Timestamp / datetime64 / datetime) a epoch seconds."""
    return pd.Timestamp(ts).timestamp()


def compute_max_drawdown(equity_curves: np.ndarray) -> np.ndarray:
    """
    Calcula el max drawdown porcentual de cada equity curve.

    Args:
        equity_curves: array 2D shape (n_runs, n_steps).

    Returns:
        array 1D shape (n_runs,) con el max DD de cada run, en valor absoluto (0.17 = 17%).
    """
    running_peak = np.maximum.accumulate(equity_curves, axis=1)
    drawdowns = (running_peak - equity_curves) / running_peak
    return drawdowns.max(axis=1)


def compute_risk_of_ruin(
    equity_curves: np.ndarray,
    initial_capital: float,
    ruin_thresholds: list[float],
) -> dict[float, float]:
    """
    Para cada umbral de ruina, calcula que % de runs lo tocaron en algun momento.

    Args:
        equity_curves: array 2D shape (n_runs, n_steps).
        initial_capital: capital inicial.
        ruin_thresholds: lista de % de drawdown que cuentan como "ruina"
                         (ej: [0.20, 0.30, 0.50] = 20%, 30%, 50%).

    Returns:
        dict {threshold: probabilidad}. Ejemplo: {0.30: 0.085} = 8.5% de runs tocaron -30%.
    """
    n_runs = equity_curves.shape[0]
    min_equity_per_run = equity_curves.min(axis=1)

    probabilities = {}
    for threshold in ruin_thresholds:
        ruin_level = initial_capital * (1.0 - threshold)
        ruined = (min_equity_per_run <= ruin_level).sum()
        probabilities[threshold] = ruined / n_runs

    return probabilities


def summarize_outcomes(
    equity_curves: np.ndarray,
    initial_capital: float,
) -> dict:
    """
    Resume los resultados de las simulaciones en percentiles utiles.

    Returns:
        dict con: final_equity_pct (percentiles 5/25/50/75/95), max_dd_pct (mismos),
                   pct_profitable, mean_final, median_final.
    """
    final_equities = equity_curves[:, -1]
    final_returns = (final_equities - initial_capital) / initial_capital
    max_dds = compute_max_drawdown(equity_curves)

    percentiles = [5, 25, 50, 75, 95]

    return {
        "n_runs": equity_curves.shape[0],
        "n_trades": equity_curves.shape[1] - 1,
        "final_return_pct": {p: float(np.percentile(final_returns, p) * 100) for p in percentiles},
        "max_dd_pct": {p: float(np.percentile(max_dds, p) * 100) for p in percentiles},
        "pct_profitable_runs": float((final_returns > 0).mean() * 100),
        "mean_final_equity": float(final_equities.mean()),
        "median_final_equity": float(np.median(final_equities)),
    }


def format_report(
    summary: dict,
    risk_of_ruin: dict[float, float],
    initial_capital: float,
    stake_pct: float,
    horizon_label: str,
    historical_trades: int,
    mode: str = "block",
    sizing_label: str | None = None,
) -> str:
    """Formatea el reporte para imprimir en consola."""
    lines = []
    lines.append("=" * 70)
    lines.append("MONTE CARLO + RISK OF RUIN")
    lines.append("=" * 70)
    mode_desc = {
        "block": "BLOCK (bloques temporales + sizing real: cap + slots concurrentes)",
        "trade": "TRADE (trades sueltos, 1 posicion secuencial — COTA OPTIMISTA)",
    }.get(mode, mode)
    lines.append(f"Modo:                   {mode_desc}")
    lines.append(f"Capital inicial:        ${initial_capital:,.2f}")
    if sizing_label:
        lines.append(f"Sizing:                 {sizing_label}")
    else:
        lines.append(f"Stake por trade:        {stake_pct * 100:.0f}% del equity (compounding)")
    lines.append(f"Pool historico:         {historical_trades:,} trades (sweep best config)")
    lines.append(f"Horizonte por sim:      {horizon_label}")
    lines.append(f"Simulaciones:           {summary['n_runs']:,}")
    lines.append("")
    lines.append("--- Distribucion del retorno final ---")
    pct = summary["final_return_pct"]
    lines.append(f"  P5  (peor 5%):    {pct[5]:+7.2f}%")
    lines.append(f"  P25:              {pct[25]:+7.2f}%")
    lines.append(f"  P50 (mediana):    {pct[50]:+7.2f}%")
    lines.append(f"  P75:              {pct[75]:+7.2f}%")
    lines.append(f"  P95 (mejor 5%):   {pct[95]:+7.2f}%")
    lines.append(f"  Promedio:         {(summary['mean_final_equity'] / initial_capital - 1) * 100:+7.2f}%")
    lines.append(f"  % runs rentables: {summary['pct_profitable_runs']:6.2f}%")
    lines.append("")
    lines.append("--- Distribucion del max drawdown ---")
    dd = summary["max_dd_pct"]
    lines.append(f"  P5  (mejor 5%):   {dd[5]:6.2f}%")
    lines.append(f"  P25:              {dd[25]:6.2f}%")
    lines.append(f"  P50 (mediana):    {dd[50]:6.2f}%")
    lines.append(f"  P75:              {dd[75]:6.2f}%")
    lines.append(f"  P95 (peor 5%):    {dd[95]:6.2f}%")
    lines.append("")
    lines.append("--- Risk of Ruin (probabilidad de tocar el umbral en algun momento) ---")
    for threshold, prob in sorted(risk_of_ruin.items()):
        lines.append(f"  Tocar -{threshold * 100:.0f}% del capital: {prob * 100:6.2f}%")
    lines.append("")
    lines.append("--- LIMITACIONES (leer antes de decidir) ---")
    if mode == "trade":
        lines.append("  MODO TRADE: samplea trades sueltos como independientes. NO modela")
        lines.append("  clustering de SL ni concurrencia de posiciones. Subestima el DD por")
        lines.append("  partida doble. Usar SOLO como cota optimista. Para decidir sizing/slots")
        lines.append("  usar --mode block (default).")
    else:
        lines.append("  MODO BLOCK: preserva clustering temporal y concurrencia de posiciones")
        lines.append("  (aplica el sizing real: cap + slots). Es mucho mas fiel que el modo")
        lines.append("  trade, pero sigue re-muestreando historia existente: si el regimen de")
        lines.append("  mercado cambia a algo no visto en los datos, subestima el riesgo.")
        lines.append("  Los black swans tipo ARIA NO estan en el pool (pares filtrados).")
    lines.append("  A horizontes largos (1+ anos) los retornos compuestos sobreestiman el")
    lines.append("  escenario realista. Tomar los percentiles como guia, no como pronostico.")
    lines.append("=" * 70)
    return "\n".join(lines)


# --- Adapter: carga de datos y ejecucion ------------------------------------

async def _load_trades_from_backtest(cfg: dict, from_sweep_table: bool = False) -> pd.DataFrame:
    """
    Corre el backtest con la mejor config y devuelve los trades.

    Args:
        cfg: config global del proyecto.
        from_sweep_table: si True, lee la mejor config de la tabla `sweep_results`
            ordenada por score DESC (= ultimo sweep ejecutado). Si False (default),
            lee del config global (= sweep_best.yaml = lo que el bot opera HOY).

    Filtra por whitelist (los pares que el bot opera HOY). Esto da una vision realista:
    Monte Carlo sobre lo que el bot va a operar, no sobre el universo aprobado completo.
    """
    if from_sweep_table:
        # Solo filas de la ULTIMA corrida: sweep_results es acumulativa y los
        # sweeps viejos (look-ahead bias, fees 0.04%) tienen scores inflados —
        # un ORDER BY score global devolvia una config de un sweep descartado.
        best = await db.fetch_one(
            "SELECT * FROM sweep_results "
            "WHERE run_time = (SELECT MAX(run_time) FROM sweep_results) "
            "ORDER BY score DESC LIMIT 1"
        )
        if not best:
            raise RuntimeError(
                "No hay filas en sweep_results. Correr `python -m tools.periodic.sweep` primero."
            )
        sig_cfg = {
            "stop_loss_pct": best["stop_loss_pct"],
            "take_profit_pct": best["take_profit_pct"],
            "max_hold_hours": best["max_hold_hours"],
            "min_hold_hours": best["min_hold_hours"],
            # lookback es parte de la config desde el sweep del 04/06/2026.
            # Filas viejas de sweep_results lo tienen NULL -> fallback 3.
            "lookback_readings": best.get("lookback_readings") or 3,
            "percentile_long": best["percentile_long"],
            "percentile_short": best["percentile_short"],
            # long_only no se guarda en sweep_results: usamos el del bot vivo
            # (sweep_best.yaml) para que el pool refleje lo que el bot opera.
            "long_only": cfg["signals"]["funding_rate"].get("long_only", False),
        }
        log.info(
            "Usando config del top de sweep_results: P%.0f/P%.0f SL=%.1f%% TP=%.1f%% Hold=%.0f-%.0fh",
            sig_cfg["percentile_long"], sig_cfg["percentile_short"],
            sig_cfg["stop_loss_pct"], sig_cfg["take_profit_pct"],
            sig_cfg["min_hold_hours"], sig_cfg["max_hold_hours"],
        )
    else:
        sig_cfg = cfg["signals"]["funding_rate"]
        log.info(
            "Usando config de sweep_best.yaml (la del bot vivo): "
            "P%.0f/P%.0f SL=%.1f%% TP=%.1f%% Hold=%.0f-%.0fh",
            sig_cfg["percentile_long"], sig_cfg["percentile_short"],
            sig_cfg["stop_loss_pct"], sig_cfg["take_profit_pct"],
            sig_cfg["min_hold_hours"], sig_cfg["max_hold_hours"],
        )
    wl = pairs.whitelist()

    log.info("Loading funding rates from DB...")
    funding_rows = await db.fetch_all(
        "SELECT symbol, timestamp, rate FROM funding_rates "
        "WHERE symbol = ANY(%s) ORDER BY symbol, timestamp",
        (wl,),
    )
    funding_df = pd.DataFrame(funding_rows)
    funding_df["timestamp"] = pd.to_datetime(funding_df["timestamp"], utc=True)

    log.info("Loading candles from DB...")
    candle_rows = await db.fetch_all(
        "SELECT symbol, timestamp, open, high, low, close, volume FROM candles "
        "WHERE timeframe = '1h' AND symbol = ANY(%s) ORDER BY symbol, timestamp",
        (wl,),
    )
    candles_df = pd.DataFrame(candle_rows)
    candles_df["timestamp"] = pd.to_datetime(candles_df["timestamp"], utc=True)

    log.info(
        "Loaded %d funding rows + %d candle rows for %d whitelisted pairs",
        len(funding_df), len(candles_df), len(wl),
    )

    # Usar la config del sweep_best.yaml — misma fuente que el bot en vivo
    bt_cfg = BacktestConfig(
        initial_capital=cfg["paper_trading"]["initial_balance"],
        stake_amount=200.0,  # No importa para Monte Carlo (usamos pnl_pct, no USD)
        max_open_positions=cfg["risk"]["max_open_positions"],
        stop_loss_pct=sig_cfg["stop_loss_pct"],
        take_profit_pct=sig_cfg["take_profit_pct"],
        max_hold_hours=sig_cfg["max_hold_hours"],
        min_hold_hours=sig_cfg["min_hold_hours"],
        lookback_readings=sig_cfg["lookback_readings"],
        percentile_long=sig_cfg["percentile_long"],
        percentile_short=sig_cfg["percentile_short"],
    )

    # Generamos signals + trades directo (mismo patron que tools/periodic/sweep.py).
    # Evitamos el wrapper run_backtest porque arrastra benchmark comparison que no
    # necesitamos para Monte Carlo.
    # long_only es CRITICO aca: hasta el 10/06/2026 no se pasaba, asi que con
    # sweep_best long-only (P_short=75 "ignorado") el pool del Monte Carlo
    # incluia todas las senales SHORT arriba de P75 — trades que el bot vivo
    # jamas opera. El stress test decidia sizing con un pool contaminado.
    long_only = sig_cfg.get("long_only", False)
    log.info(
        "Generating signals + simulating trades with sweep_best config (long_only=%s)...",
        long_only,
    )
    signals = compute_funding_signals_backtest(
        funding_df,
        lookback_readings=bt_cfg.lookback_readings,
        percentile_long=bt_cfg.percentile_long,
        percentile_short=bt_cfg.percentile_short,
        long_only=long_only,
    )
    if not signals:
        return pd.DataFrame()
    trades_list = _simulate_trades(signals, candles_df, bt_cfg)
    return pd.DataFrame(trades_list)


async def main():
    parser = argparse.ArgumentParser(description="Monte Carlo + Risk of Ruin")
    parser.add_argument("--mode", choices=["block", "trade"], default="block",
                        help="block (default): bloques temporales + sizing real (cap+slots). "
                             "trade: trades sueltos secuenciales (cota optimista, viejo).")
    parser.add_argument("--block-days", type=float, default=14.0,
                        help="Modo block: largo de cada bloque temporal muestreado en dias "
                             "(default: 14). Mas grande = preserva mas estructura, menos mezcla.")
    parser.add_argument("--runs", type=int, default=10000,
                        help="Cantidad de simulaciones (default: 10.000)")
    parser.add_argument("--horizon-trades", type=int, default=60,
                        help="Trades por simulacion (default: 60, ~2 meses al ritmo actual). "
                             "A horizontes mas largos el bootstrap subestima la varianza real.")
    parser.add_argument("--horizon-years", type=float, default=None,
                        help="Alternativa: horizonte en anos. Override de --horizon-trades. "
                             "AVISO: a 1+ anos los retornos compuestos del bootstrap son "
                             "matematicamente correctos pero engañosos (asume independencia).")
    parser.add_argument("--ruin-pct", type=float, nargs="+", default=[20.0, 30.0, 50.0],
                        help="Umbrales de ruina en %% (default: 20 30 50)")
    parser.add_argument("--seed", type=int, default=42,
                        help="Seed para reproducibilidad (default: 42)")
    parser.add_argument(
        "--from-sweep-table",
        action="store_true",
        help="Leer la config del top de sweep_results en lugar de sweep_best.yaml. "
             "Util para validar el resultado de un sweep nuevo antes de actualizar el yaml.",
    )
    args = parser.parse_args()

    setup_logging("INFO")
    cfg = load_config()
    await db.init_pool(cfg)

    try:
        trades = await _load_trades_from_backtest(cfg, from_sweep_table=args.from_sweep_table)
    finally:
        await db.close_pool()

    if trades.empty:
        print("ERROR: el backtest no produjo trades. Verifica que la DB tenga datos.")
        return

    initial_capital = float(cfg["paper_trading"]["initial_balance"])
    max_position_pct = float(cfg["risk"]["max_position_pct"])
    max_open_positions = int(cfg["risk"]["max_open_positions"])
    n_historical = len(trades)
    span_days = (trades["exit_time"].max() - trades["entry_time"].min()).days
    trades_per_year = n_historical / max(span_days / 365.0, 0.001)
    ruin_thresholds = [pct / 100.0 for pct in args.ruin_pct]

    if args.mode == "trade":
        # --- Modo viejo: trades sueltos (cota optimista) ---
        pnl_pct = trades["pnl_pct"].to_numpy(dtype=np.float64) / 100.0
        if args.horizon_years is not None:
            n_trades_per_sim = max(int(args.horizon_years * trades_per_year), 1)
            horizon_label = f"{n_trades_per_sim:,} trades (~{args.horizon_years:g} anos a {trades_per_year:.0f} trades/ano)"
        else:
            n_trades_per_sim = args.horizon_trades
            approx_days = (args.horizon_trades / max(trades_per_year, 1)) * 365
            horizon_label = f"{args.horizon_trades:,} trades (~{approx_days:.0f} dias al ritmo historico)"

        log.info("Modo TRADE: %d runs de %d trades (stake=%.0f%%)...",
                 args.runs, n_trades_per_sim, max_position_pct * 100)
        equity_curves = simulate_equity_curves(
            pnl_pct=pnl_pct, initial_capital=initial_capital,
            stake_pct=max_position_pct, n_runs=args.runs,
            n_trades_per_sim=n_trades_per_sim, seed=args.seed,
        )
        sizing_label = None
    else:
        # --- Modo block (default): bloques temporales + sizing real ---
        if args.horizon_years is not None:
            horizon_days = args.horizon_years * 365.0
            horizon_label = f"~{args.horizon_years:g} anos ({horizon_days:.0f} dias) en bloques de {args.block_days:g}d"
        else:
            # Default: mismo horizonte temporal aprox que --horizon-trades al ritmo historico
            horizon_days = (args.horizon_trades / max(trades_per_year, 1)) * 365
            horizon_label = f"~{horizon_days:.0f} dias en bloques de {args.block_days:g}d (~{args.horizon_trades} trades al ritmo historico)"

        trade_records = [
            {
                "entry_time": t["entry_time"],
                "exit_time": t["exit_time"],
                "pnl_pct": t["pnl_pct"] / 100.0,
                # fees vienen en USD sobre stake fijo $200 -> a fraccion del stake
                "fees_frac": (t["fees_usd"] / 200.0) if t.get("fees_usd") else 0.0,
                "symbol": t["symbol"],
            }
            for _, t in trades.sort_values("entry_time").iterrows()
        ]
        log.info("Modo BLOCK: %d runs, horizonte %.0f dias, bloques %.0fd, sizing cap=%.0f%% x %d slots...",
                 args.runs, horizon_days, args.block_days, max_position_pct * 100, max_open_positions)
        equity_curves = simulate_block_equity_curves(
            trades=trade_records, initial_capital=initial_capital,
            max_position_pct=max_position_pct, max_open_positions=max_open_positions,
            block_days=args.block_days, n_runs=args.runs,
            horizon_days=horizon_days, seed=args.seed,
        )
        sizing_label = f"cap {max_position_pct*100:.0f}% x {max_open_positions} slots = {max_position_pct*max_open_positions*100:.0f}% exposicion max (sizing real del bot)"

    summary = summarize_outcomes(equity_curves, initial_capital)
    risk_of_ruin = compute_risk_of_ruin(equity_curves, initial_capital, ruin_thresholds)

    print()
    print(format_report(summary, risk_of_ruin, initial_capital, max_position_pct,
                        horizon_label, n_historical, mode=args.mode,
                        sizing_label=sizing_label))


if __name__ == "__main__":
    asyncio.run(main())
