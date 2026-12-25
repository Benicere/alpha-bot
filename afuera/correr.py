"""
AFUERA — corrida completa contra los criterios firmados en REGISTRO.md.

Aplica el mismo cuestionario a todas las mecánicas y a las varas de comparación,
y contesta los 6 criterios de muerte uno por uno. No decide nada: imprime los
números y deja la comparación contra el criterio a la vista.

Correr:  .venv/Scripts/python.exe -m afuera.correr
"""

from __future__ import annotations

import sys
from pathlib import Path

import pandas as pd

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT))

from afuera import estrategias as E
from afuera import lab
from afuera.datos import UNIVERSO, cargar

SALIDA = Path(__file__).resolve().parent


def construir_configs(close: pd.DataFrame) -> dict[str, pd.DataFrame]:
    """Todas las configuraciones del grid pre-registrado."""
    cfgs: dict[str, pd.DataFrame] = {}

    # --- varas de comparación (no son estrategias) ---
    cfgs["VARA hold SPY"] = E.hold(close, ["SPY"])
    cfgs["VARA 60/40"] = E.sesenta_cuarenta(close)
    cfgs["VARA equal-weight 6"] = E.hold(close)

    # --- M1: trend absoluto ---
    for v in (50, 100, 200):
        cfgs[f"M1 trend{v}"] = E.trend(close, v)

    # --- M2: momentum transversal ---
    for lb, nombre in ((63, "3m"), (126, "6m"), (252, "12m")):
        for k in (1, 2, 3):
            cfgs[f"M2 mom{nombre} k{k}"] = E.momentum_xs(close, lb, k)

    # --- M3: paridad de riesgo ---
    cfgs["M3 riskparity"] = E.risk_parity(close)
    cfgs["M3 riskparity+trend"] = E.risk_parity(close, con_trend=True)

    return cfgs


def evaluar_todo(close: pd.DataFrame, cfgs: dict[str, pd.DataFrame],
                 vol_targets=(None, 0.10, 0.15)) -> pd.DataFrame:
    """Corre cada config con y sin vol targeting. Devuelve la tabla completa."""
    filas = []
    for nombre, tw in cfgs.items():
        for vt in vol_targets:
            # Las varas se corren tal cual: son "no hacer nada", y escalarlas
            # por volatilidad ya sería hacer algo.
            if nombre.startswith("VARA") and vt is not None:
                continue

            etiqueta = nombre if vt is None else f"{nombre} vt{int(vt*100)}"
            curva, st = lab.simular(close, tw, vol_target=vt)
            m = lab.metricas(curva)
            filas.append({"estrategia": etiqueta, **m,
                          "expo_media": st["expo_media"],
                          "turnover_anual": st["turnover"] /
                          ((close.index[-1] - close.index[0]).days / 365.25)})
    return pd.DataFrame(filas).set_index("estrategia")


def partir_en_mitades(close: pd.DataFrame) -> tuple[pd.DataFrame, pd.DataFrame]:
    medio = close.index[len(close) // 2]
    return close.loc[:medio], close.loc[medio:]


def main() -> int:
    print("=" * 78)
    print("  AFUERA — ¿hay algo fuera de cripto? (criterios en REGISTRO.md)")
    print("=" * 78)

    close = cargar(UNIVERSO)
    años = (close.index[-1] - close.index[0]).days / 365.25
    print(f"\nUniverso: {', '.join(close.columns)}")
    print(f"Período : {close.index[0].date()} -> {close.index[-1].date()} "
          f"({años:.1f} años, {len(close)} ruedas)")
    print(f"Costos  : {lab.COST_PER_SIDE*100:.3f}% por lado | {lab.TRADING_DAYS} días/año")

    cfgs = construir_configs(close)
    tabla = evaluar_todo(close, cfgs)
    tabla.to_csv(SALIDA / "resultados.csv")

    # ---------------------------------------------------------------- tabla
    print("\n" + "=" * 78)
    print("  RESULTADOS (ordenado por Sharpe)")
    print("=" * 78)
    orden = tabla.sort_values("sharpe", ascending=False)
    vista = orden[["cagr", "sharpe", "max_dd", "calmar", "vol",
                   "meses_pos", "expo_media"]].copy()
    for c in ("cagr", "max_dd", "vol", "meses_pos", "expo_media"):
        vista[c] = (vista[c] * 100).round(1)
    vista["sharpe"] = vista["sharpe"].round(2)
    vista["calmar"] = vista["calmar"].round(2)
    print(vista.to_string())

    # ------------------------------------------------------- criterio 1 y 2
    vara = tabla.loc["VARA 60/40"]
    print("\n" + "=" * 78)
    print("  CRITERIO 1 — Sharpe >= 0.8 Y MaxDD <= 25% Y CAGR >= 8%")
    print("=" * 78)
    c1 = tabla[(tabla.sharpe >= 0.8) & (tabla.max_dd >= -0.25) & (tabla.cagr >= 0.08)]
    print(f"  Configs que cumplen las tres juntas: {len(c1)} de {len(tabla)}")
    if len(c1):
        print(c1[["cagr", "sharpe", "max_dd"]].round(3).to_string())
    else:
        print("  Por separado: "
              f"{(tabla.sharpe >= 0.8).sum()} con Sharpe>=0.8, "
              f"{(tabla.max_dd >= -0.25).sum()} con MaxDD<=25%, "
              f"{(tabla.cagr >= 0.08).sum()} con CAGR>=8%")

    print("\n" + "=" * 78)
    print("  CRITERIO 2 — le gana al 60/40 (Sharpe mayor Y MaxDD no peor)")
    print("=" * 78)
    print(f"  Vara 60/40: CAGR {vara.cagr*100:.2f}% | Sharpe {vara.sharpe:.2f} "
          f"| MaxDD {vara.max_dd*100:.1f}%")
    c2 = tabla[(tabla.sharpe > vara.sharpe) & (tabla.max_dd >= vara.max_dd)]
    c2 = c2[~c2.index.str.startswith("VARA")]
    print(f"  Configs que le ganan: {len(c2)}")
    if len(c2):
        print(c2[["cagr", "sharpe", "max_dd"]].round(3)
              .sort_values("sharpe", ascending=False).to_string())

    # Los que pasan 1 y 2 son los únicos que siguen. Si no hay, se dice.
    vivos = [i for i in c1.index if i in set(c2.index)]
    print(f"\n  >>> Pasan criterios 1 Y 2: {len(vivos)}")
    for v in vivos:
        print(f"      - {v}")
    if not vivos:
        print("      (ninguna — el resto de los criterios no se evalúa)")
        return 0

    # --------------------------------------------------------- criterio 3
    print("\n" + "=" * 78)
    print("  CRITERIO 3 — estabilidad temporal (positivo en ambas mitades)")
    print("=" * 78)
    a, b = partir_en_mitades(close)
    print(f"  Mitad 1: {a.index[0].date()} -> {a.index[-1].date()}")
    print(f"  Mitad 2: {b.index[0].date()} -> {b.index[-1].date()}\n")

    estables = []
    for v in vivos:
        base, vt = (v.rsplit(" vt", 1) + [None])[:2]
        tw_a = construir_configs(a).get(base)
        tw_b = construir_configs(b).get(base)
        if tw_a is None:
            continue
        kw = {"vol_target": int(vt) / 100} if vt else {}
        m_a = lab.metricas(lab.simular(a, tw_a, **kw)[0])
        m_b = lab.metricas(lab.simular(b, tw_b, **kw)[0])
        ok = m_a["cagr"] > 0 and m_b["cagr"] > 0
        estables.append(v) if ok else None
        print(f"  {'OK ' if ok else 'NO '} {v:32s} "
              f"mitad1 {m_a['cagr']*100:6.2f}%  mitad2 {m_b['cagr']*100:6.2f}%")

    if not estables:
        print("\n  >>> Ninguna pasa el criterio 3. MUERTO.")
        return 0

    # ------------------------------------------------- criterios 4, 5 y 6
    print("\n" + "=" * 78)
    print("  CRITERIOS 4, 5 y 6 — walk-forward, costos x3, ruina")
    print("=" * 78)
    for v in estables:
        base, vt = (v.rsplit(" vt", 1) + [None])[:2]
        tw = cfgs[base]
        kw = {"vol_target": int(vt) / 100} if vt else {}

        wf = lab.walk_forward(close, tw, **kw)
        curva, _ = lab.simular(close, tw, **kw)
        caro, _ = lab.simular(close, tw, cost_mult=3.0, **kw)
        m, mc = lab.metricas(curva), lab.metricas(caro)
        bs = lab.bootstrap(curva)
        retencion = mc["cagr"] / m["cagr"] if m["cagr"] > 0 else 0

        print(f"\n  {v}")
        print(f"    4) walk-forward : {wf['pct_positivas']*100:.0f}% positivas "
              f"de {wf['n_ventanas']} ventanas anuales "
              f"(mediana {wf['mediana']*100:+.1f}%, peor {wf['peor']*100:+.1f}%) "
              f"{'OK' if wf['pct_positivas'] >= 0.60 else 'FALLA'}")
        print(f"    5) costos x3    : conserva {retencion*100:.0f}% del CAGR "
              f"({m['cagr']*100:.2f}% -> {mc['cagr']*100:.2f}%) "
              f"{'OK' if retencion > 0.50 else 'FALLA'}")
        print(f"    6) ruina        : P(perder 50%) = {bs['p_ruina50']*100:.2f}% "
              f"| P(año negativo) = {bs['p_year_neg']*100:.0f}% "
              f"| DD p90 {bs['dd_p90']*100:.1f}% "
              f"{'OK' if bs['p_ruina50'] < 0.05 else 'FALLA'}")

    print("\n  Tabla completa guardada en afuera/resultados.csv")
    return 0


if __name__ == "__main__":
    sys.exit(main())
