"""
Replay histórico del bot de trend: ¿el código que va a operar reproduce el
backtest que lo validó?

Esta es la pieza que faltó con el carry. Allá el bot vivo corrió 54 días una
estrategia distinta a la validada (universo de 8 pares en vez de 36) y nadie lo
notó hasta que el resultado fue ~0. Acá se verifica ANTES: se corre
`src/trend/core.decide()` día por día sobre 6 años de historia, exactamente
como lo haría el bot vivo (solo con datos hasta ese día), y se compara contra
el backtest de `patio_de_recreo/`.

La comparación usa el costo con que se validó el backtest, no el que cobra el
bot: el patio cobró el fee de futuros y el bot cobra el de spot. Lo que se
verifica es la LÓGICA; con tarifas distintas las curvas se separarían por la
tarifa y el veredicto no distinguiría una cosa de la otra. Lo que rinde con el
costo real se imprime aparte.

Si las dos curvas no coinciden, el bot NO es la estrategia validada.

Uso:
  .venv/Scripts/python.exe -m tools.analysis.trend_replay
  ... --sin-umbral      (ignora MIN_REBALANCE_PCT, para aislar su efecto)
"""

from __future__ import annotations

import argparse
import os
import sys
from pathlib import Path

import numpy as np
import pandas as pd
import psycopg
from dotenv import load_dotenv
from psycopg.rows import dict_row

ROOT = Path(__file__).resolve().parents[2]
sys.path.insert(0, str(ROOT))

from src.trend import core
from src.trend.live import TrendExecutor

SIMBOLOS = ["BTC/USDT:USDT", "ETH/USDT:USDT"]

# Mismo umbral que usa el bot vivo para negarse a operar. Se importa en vez de
# repetirse: si algún día se afloja allá, acá no puede quedar más exigente.
MAX_ATRASO_DIAS = TrendExecutor.MAX_STALENESS_DAYS
# Lo que cobra el bot por lado, por la misma razón.
COSTO_DEL_BOT = TrendExecutor.COSTO_POR_LADO


def cargar_precios() -> pd.DataFrame:
    load_dotenv(ROOT / ".env")
    dsn = (f"host=localhost port=5432 dbname=alpha_bot user=postgres "
           f"password={os.environ['POSTGRES_PASSWORD']}")
    with psycopg.connect(dsn, row_factory=dict_row) as conn:
        rows = conn.execute(
            "SELECT symbol, timestamp, close FROM candles "
            "WHERE timeframe='1h' AND symbol = ANY(%s) ORDER BY timestamp",
            (SIMBOLOS,)).fetchall()
    df = pd.DataFrame(rows)
    df["timestamp"] = pd.to_datetime(df["timestamp"], utc=True)
    df["close"] = df["close"].astype(float)
    return df.pivot_table(index="timestamp", columns="symbol",
                          values="close").resample("1D").last().dropna(how="all")


def replay(close: pd.DataFrame, usar_umbral: bool = True,
           costo_por_lado: float = COSTO_DEL_BOT) -> tuple[pd.Series, pd.DataFrame]:
    """Corre el core del bot vivo día por día. Devuelve (equity, diario)."""
    fechas = close.index
    hist: dict[str, list[float]] = {s: [] for s in close.columns}
    equity = 1.0
    pesos: dict[str, float] = {s: 0.0 for s in close.columns}
    filas, curva = [], []
    min_pct = core.MIN_REBALANCE_PCT if usar_umbral else 0.0

    for i, fecha in enumerate(fechas):
        # 1) el mercado se mueve: los pesos de ayer capturan el retorno de hoy
        if i > 0:
            growth = 1.0
            for s in close.columns:
                p0, p1 = close[s].iloc[i - 1], close[s].iloc[i]
                if pd.notna(p0) and pd.notna(p1) and p0 > 0:
                    growth += pesos[s] * (p1 / p0 - 1.0)
            equity *= growth
            if growth > 0:
                for s in close.columns:
                    p0, p1 = close[s].iloc[i - 1], close[s].iloc[i]
                    if pd.notna(p0) and pd.notna(p1) and p0 > 0:
                        pesos[s] = pesos[s] * (p1 / p0) / growth

        # 2) el bot ve el cierre de hoy y decide (igual que en vivo)
        for s in close.columns:
            v = close[s].iloc[i]
            if pd.notna(v):
                hist[s].append(float(v))
        d = core.decide(hist)

        ordenes = core.rebalance_orders(pesos, d.target_weights, equity, min_pct)
        costo = sum(abs(o) for o in ordenes.values()) / equity * costo_por_lado if equity else 0.0
        equity *= max(0.0, 1.0 - costo)
        # El peso queda EN el objetivo, no en "el anterior mas la orden dividida
        # por el equity ya descontado de costos" — eso dejaba una deriva chica
        # que se acumulaba a lo largo de 6 anios.
        for s in ordenes:
            pesos[s] = d.target_weights.get(s, 0.0)

        curva.append(equity)
        # turnover como FRACCION del capital de ese dia: sumar USD crudos daria
        # un numero inflado, porque el equity crece 5.9x a lo largo del periodo
        # y una orden del 20% al final "pesa" mas en USD que la misma al principio.
        filas.append({"fecha": fecha, "equity": equity, "vol_scale": d.vol_scale,
                      "vol_medida": d.realized_vol, "n_ordenes": len(ordenes),
                      "turnover": (sum(abs(o) for o in ordenes.values()) / equity
                                   if equity > 0 else 0.0),
                      "usd_operado": sum(abs(o) for o in ordenes.values()),
                      **{f"señal_{s.split('/')[0]}": d.signals.get(s, False)
                         for s in close.columns},
                      **{f"peso_{s.split('/')[0]}": pesos.get(s, 0.0)
                         for s in close.columns}})

    return pd.Series(curva, index=fechas), pd.DataFrame(filas)


def backtest_referencia(close: pd.DataFrame) -> tuple[pd.Series, float]:
    """La curva del patio de recreo (la estrategia tal como fue validada) y el
    costo por lado con que se validó."""
    sys.path.insert(0, str(ROOT / "patio_de_recreo"))
    import estrategias as E
    import lab
    return (lab.simular(close, E.trend(close, core.MA_WINDOW),
                        vol_target=core.VOL_TARGET)[0], lab.COST_PER_SIDE)


def metricas(c: pd.Series) -> dict:
    c = c.dropna()
    años = (c.index[-1] - c.index[0]).days / 365.25
    cagr = (c.iloc[-1] / c.iloc[0]) ** (1 / años) - 1
    d = c.pct_change().dropna()
    peak = c.cummax()
    return {"cagr": cagr, "sharpe": float(d.mean() / d.std() * np.sqrt(365)),
            "max_dd": float(((c - peak) / peak).min()), "final": float(c.iloc[-1])}


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("--sin-umbral", action="store_true")
    args = ap.parse_args()

    close = cargar_precios()
    print(f"Precios: {len(close)} días x {len(close.columns)} pares "
          f"({close.index[0].date()} -> {close.index[-1].date()})\n")

    # El replay lee la DB LOCAL, que solo se actualiza cuando alguien corre el
    # collector a mano. El bot vive en el VPS con su propia DB al día. Si nadie
    # backfillea, esta herramienta sigue imprimiendo "PARIDAD OK" sobre datos
    # viejos: un OK que no cubre los días que el bot realmente operó tranquiliza
    # sin verificar nada, que es peor que un error. El bot vivo ya se niega a
    # operar con datos atrasados; su verificador tiene que ser igual de estricto.
    atraso = (pd.Timestamp.now(tz="UTC").normalize() - close.index[-1]).days
    datos_frescos = atraso <= MAX_ATRASO_DIAS
    if not datos_frescos:
        print("!" * 72)
        print(f"  DATOS ATRASADOS {atraso} DIAS (ultimo cierre: {close.index[-1].date()}).")
        print("  Lo que sigue verifica la paridad SOLO hasta esa fecha: NO cubre lo")
        print("  que el bot decidio despues, y el bloque 'ESTADO HOY' de abajo no es")
        print("  el estado de hoy.")
        print("  Para que este replay vuelva a significar algo:")
        print("    .venv/Scripts/python.exe -m src.collector.main --backfill")
        print("!" * 72 + "\n")

    curva_ref, costo_ref = backtest_referencia(close)
    curva_bot, diario = replay(close, usar_umbral=not args.sin_umbral,
                               costo_por_lado=costo_ref)

    m_bot, m_ref = metricas(curva_bot), metricas(curva_ref)
    print("=" * 72)
    print("¿EL BOT VIVO REPRODUCE EL BACKTEST?")
    print("=" * 72)
    print(f"{'':18}{'BOT (core real)':>18}{'BACKTEST':>14}{'diferencia':>14}")
    for k, fmt in [("cagr", "{:.2%}"), ("sharpe", "{:.3f}"),
                   ("max_dd", "{:.2%}"), ("final", "{:.3f}x")]:
        print(f"  {k:16}{fmt.format(m_bot[k]):>18}{fmt.format(m_ref[k]):>14}"
              f"{fmt.format(m_bot[k] - m_ref[k]):>14}")

    comun = curva_bot.index.intersection(curva_ref.index)
    a = curva_bot.reindex(comun) / curva_bot.reindex(comun).iloc[0]
    b = curva_ref.reindex(comun) / curva_ref.reindex(comun).iloc[0]
    dif = (a - b).abs() / b
    print(f"\n  desvío relativo entre curvas: mediana {dif.median():.3%} | "
          f"máximo {dif.max():.2%}")
    corr = a.pct_change().corr(b.pct_change())
    print(f"  correlación de retornos diarios: {corr:.5f}")

    # La verificacion que decide NO es la correlacion de la curva: es si el bot
    # toma las MISMAS DECISIONES. Dos implementaciones de la misma estrategia
    # pueden diferir en el tamaño de la posicion (el core mide la volatilidad
    # hasta hoy, el backtest hasta ayer) sin ser estrategias distintas. Lo que
    # las haria distintas es comprar en dias distintos.
    ref_sig = (close > close.rolling(core.MA_WINDOW).mean())
    dif_sig = 0
    print("\n  SEÑALES (comprar / no comprar), dia por dia:")
    for s in close.columns:
        k = s.split("/")[0]
        col = [c for c in diario.columns if c.startswith("se") and c.endswith(k)][0]
        bot_sig = diario.set_index("fecha")[col].astype(bool)
        r = ref_sig[s].reindex(bot_sig.index).fillna(False)
        d_ = int((bot_sig != r).sum())
        dif_sig += d_
        print(f"    {k}: {len(bot_sig) - d_}/{len(bot_sig)} identicas, difieren {d_} dias")

    ok = dif_sig == 0 and abs(m_bot["cagr"] - m_ref["cagr"]) < 0.03
    if ok and not datos_frescos:
        veredicto = (f"PARIDAD OK HASTA {close.index[-1].date()} — sin verificar los "
                     f"ultimos {atraso} dias (datos viejos)")
    elif ok:
        veredicto = "PARIDAD OK — el bot es la estrategia validada"
    else:
        veredicto = "*** NO COINCIDEN - revisar ***"
    print(f"\n  VEREDICTO: {veredicto}")
    if ok and abs(m_bot["cagr"] - m_ref["cagr"]) > 0.001:
        print(f"    (la diferencia de {m_bot['cagr'] - m_ref['cagr']:+.2%} de CAGR es de "
              f"sizing, no de decisiones: el core mide la volatilidad hasta hoy\n"
              f"     y el backtest hasta ayer. Sin look-ahead: al cierre del dia, el\n"
              f"     retorno del dia ya ocurrio.)")

    # Lo de arriba verifica la lógica. De acá en adelante, el bot cobrando lo
    # que cobra de verdad: las decisiones son las mismas, cambia el equity.
    curva_real, diario = replay(close, usar_umbral=not args.sin_umbral)
    m_real = metricas(curva_real)
    print(f"\n  CON EL COSTO DEL BOT ({COSTO_DEL_BOT:.2%} por lado; el backtest "
          f"cobró {costo_ref:.2%}):")
    print(f"    cagr {m_real['cagr']:.2%} ({m_real['cagr'] - m_bot['cagr']:+.2%}) | "
          f"sharpe {m_real['sharpe']:.3f} | max_dd {m_real['max_dd']:.2%} | "
          f"final {m_real['final']:.3f}x")

    print("\n" + "=" * 72)
    print("ACTIVIDAD OPERATIVA (lo que el bot va a hacer de verdad)")
    print("=" * 72)
    años = (close.index[-1] - close.index[0]).days / 365.25
    dias_op = int((diario["n_ordenes"] > 0).sum())
    print(f"  días que manda alguna orden: {dias_op} de {len(diario)} "
          f"({dias_op / len(diario):.0%}) = {dias_op / años:.0f} por año")
    print(f"  turnover (fraccion del capital): {diario['turnover'].sum():.1f}x total "
          f"= {diario['turnover'].sum() / años:.1f}x por año")
    print(f"  exposición media cuando está adentro: "
          f"{diario.loc[diario['vol_scale'] > 0, 'vol_scale'].mean():.0%}")
    en_mercado = (diario[[c for c in diario if c.startswith('peso_')]].sum(axis=1) > 0.01)
    print(f"  tiempo con posición: {en_mercado.mean():.0%}")

    out = ROOT / "patio_de_recreo" / "replay_diario.csv"
    diario.to_csv(out, index=False)
    print(f"\n  detalle diario -> {out}")

    print("\n" + "=" * 72)
    if datos_frescos:
        print("ESTADO HOY (lo que haría el bot si arrancara ahora)")
    else:
        print(f"ESTADO AL {close.index[-1].date()} — NO ES EL DE HOY (datos {atraso} días viejos)")
    print("=" * 72)
    ult = diario.iloc[-1]
    for s in close.columns:
        k = s.split("/")[0]
        print(f"  {k:5} señal={'COMPRADO' if ult[f'señal_{k}'] else 'AFUERA':9} "
              f"precio={close[s].iloc[-1]:>10,.1f} "
              f"MA{core.MA_WINDOW}={close[s].tail(core.MA_WINDOW).mean():>10,.1f}")
    print(f"  exposición objetivo: {ult['vol_scale']:.0%} | "
          f"vol medida: {ult['vol_medida']:.0%}")


if __name__ == "__main__":
    main()
