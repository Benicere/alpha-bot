"""
MACRO / TEST 4 - el regimen macro como FILTRO sobre lo que ya se probo.

Es la pregunta mas honesta de todo el encargo. Las mecanicas de precio ya se
midieron: `EXPLORACION_LIBRE.md` dejo trend absoluto con Sharpe 0,68-0,76 y el
60/40 con 0,80. Si el estado macro tiene informacion que el precio no tiene,
tiene que aparecer aca: mismo motor, misma mecanica, la unica diferencia es
apagar la exposicion cuando el mundo esta en rojo.

Y tiene una ventaja metodologica sobre los tests 1-3: el filtro no elige QUE
comprar, solo CUANDO estar afuera. Eso reduce a la mitad los grados de libertad
y hace que la comparacion base-vs-filtrada sea casi un experimento controlado -
la unica variable que cambia es la senal macro.

## El detalle que decide el resultado: adonde va el capital apagado

Cuando el filtro apaga, el capital va a CASH, que es un activo con su curva de
verdad (letra a 3 meses del dia). Poner 0% ahi -que es lo que hace `lab.simular`
con el peso no asignado- regalaria 4,5% anual promedio y en 1981 regalaria 14%.
Es el mismo error que arruinaria el test 1, y la razon por la que `datos_macro`
construye la serie de efectivo antes que cualquier otra cosa.

## Dos universos

- LARGO (1970-2026): trend sobre el S&P y el bono a 10 anios sinteticos.
  56 anios, que es lo unico que da muestra para hablar de regimenes.
- CLASES (2006-2026): los seis del pre-registro de `afuera/` + efectivo, que es
  donde el proyecto ya midio trend, momentum y paridad de riesgo. Aca la
  comparacion es directa contra numeros ya publicados.

Correr: .venv/Scripts/python.exe -m afuera.agentes.macro.exp_4_filtro_trend
"""

from __future__ import annotations

import sys
import warnings
from pathlib import Path

import numpy as np
import pandas as pd

RAIZ = Path(__file__).resolve().parents[3]
if str(RAIZ) not in sys.path:
    sys.path.insert(0, str(RAIZ))

from afuera import lab                                    # noqa: E402
from afuera import mecanicas as M                         # noqa: E402
from afuera.datos import cargar                           # noqa: E402
from afuera.agentes.macro import comun as C               # noqa: E402
from afuera.agentes.macro.datos_macro import (            # noqa: E402
    curva_efectivo, panel_largo)

warnings.filterwarnings("ignore")
SALIDA = Path(__file__).resolve().parent


def con_efectivo(w: pd.DataFrame, cash_col: str) -> pd.DataFrame:
    """
    Lo que no esta invertido en riesgo, va a la letra del Tesoro.

    ESTO NO ES COSMETICO Y CASI ARRUINA EL TEST. La primera version de este
    archivo se lo aplicaba solo a la version FILTRADA: la estrategia con filtro
    cobraba intereses sobre el capital apagado y la misma estrategia sin filtro
    no cobraba nada por su capital ocioso. Resultado: "32 de 32 filtros mejoran
    la base", que es la clase de numero perfecto que en este proyecto siempre
    significa que el experimento se esta midiendo a si mismo.

    Con la tasa promediando 4,5% durante 56 anios, esa asimetria vale mas que
    cualquier senal macro. La base y la filtrada tienen que remunerar el
    efectivo con la misma regla o la comparacion no dice nada.

    Sexta aparicion del mismo patron del proyecto (el SL del min_hold, el
    funding predicho, los SHORTs fantasma, el universo del carry, el vol
    targeting que deshacia el apalancamiento). Se detecto por el mismo sintoma
    de siempre: un resultado demasiado prolijo.
    """
    w2 = w.copy()
    riesgo = [c for c in w.columns if c != cash_col]
    w2[cash_col] = 1.0 - w2[riesgo].sum(axis=1)
    return w2


def aplicar_filtro(w: pd.DataFrame, verde: pd.Series, cash_col: str,
                   apagado: float = 0.0) -> pd.DataFrame:
    """
    En rojo, la exposicion baja a `apagado` y el resto se va a efectivo.

    Con `apagado=0` el filtro es un interruptor; con 0,5 es un atenuador. El
    atenuador importa: una senal debil puede aportar bajando a la mitad y
    destruir apagando del todo.
    """
    w2 = w.copy()
    en = verde.reindex(w.index).fillna(True).astype(bool).values
    riesgo = [c for c in w.columns if c != cash_col]
    w2.loc[~en, riesgo] = w.loc[~en, riesgo] * apagado
    return con_efectivo(w2, cash_col)


def bloque(nombre: str, precios: pd.DataFrame, bases: dict, filtros: dict,
           vara_w: dict, cash_col: str, archivo: str) -> pd.DataFrame:
    idx = precios.index
    anos = (idx[-1] - idx[0]).days / 365.25
    cash = precios[cash_col]
    print(f"\n{'='*78}\n=== {nombre} ===")
    print(f"{len(precios)} ruedas | {idx[0].date()} -> {idx[-1].date()} | "
          f"{anos:.1f} anios | base: {', '.join(bases)}")

    print("\n--- EVENTOS de cada filtro (episodios en rojo) ---")
    for n, s in filtros.items():
        e = C.eventos(~s.reindex(idx).fillna(True).astype(bool))
        print(f"  {n:28s} episodios {e['n_episodios']:4d} "
              f"({e['n_episodios']/anos:4.1f}/anio) | rojo {e['pct_tiempo']:5.1%} | "
              f"mediana {e['duracion_mediana_d']:5.0f}d")

    vara_curva, _ = lab.simular(precios, M.pesos_fijos(precios, vara_w))
    vol_obj = lab.metricas(vara_curva)["vol"]
    tramos = C.cortes(idx, 3)

    def por_tramo(cur):
        out = {}
        for j, (a, b) in enumerate(tramos, 1):
            sc = cash.loc[a:b] / cash.loc[a:b].iloc[0]
            v = vara_curva.loc[a:b] / vara_curva.loc[a:b].iloc[0]
            mv = lab.metricas(v)
            e, _ = C.escalar_a_vol(cur.loc[a:b] / cur.loc[a:b].iloc[0], sc, mv["vol"])
            out[f"t{j}_pp"] = (lab.metricas(e)["cagr"] - mv["cagr"]) * 100
        return out

    def fila(nom, cur, extra):
        esc, f = C.escalar_a_vol(cur, cash, vol_obj)
        m, mi = lab.metricas(cur), lab.metricas(esc)
        return {"estrategia": nom, **extra, "cagr": m["cagr"], "sharpe": m["sharpe"],
                "max_dd": m["max_dd"], "factor": f, "cagr_ir": mi["cagr"],
                "sharpe_ir": mi["sharpe"], "dd_ir": mi["max_dd"], **por_tramo(cur)}

    filas = [fila("VARA 60/40", vara_curva, {"tipo": "vara", "base": "-", "filtro": "-"})]
    for bn, bw0 in bases.items():
        bw = con_efectivo(bw0, cash_col)      # la base tambien cobra por su ocioso
        cur, _ = lab.simular(precios, bw)
        filas.append(fila(f"{bn} (sin filtro)", cur,
                          {"tipo": "base", "base": bn, "filtro": "-"}))
        for fn, fs in filtros.items():
            for ap in (0.0, 0.5):
                w = aplicar_filtro(bw, fs, cash_col, ap)
                cur2, _ = lab.simular(precios, w)
                filas.append(fila(f"{bn} + {fn} ap{ap}", cur2,
                                  {"tipo": "filtrada", "base": bn, "filtro": fn,
                                   "apagado": ap}))

    df = pd.DataFrame(filas)
    base_ir = float(df.loc[df.estrategia == "VARA 60/40", "cagr_ir"].iloc[0])
    df["vs_vara_pp"] = (df["cagr_ir"] - base_ir) * 100
    df["min_tramo_pp"] = df[["t1_pp", "t2_pp", "t3_pp"]].min(axis=1)
    df.to_csv(SALIDA / archivo, index=False)

    cols = ["estrategia", "cagr_ir", "sharpe_ir", "dd_ir", "vs_vara_pp",
            "t1_pp", "t2_pp", "t3_pp", "min_tramo_pp"]
    print("\n--- VARA Y BASES SIN FILTRO (a igual riesgo que el 60/40) ---")
    print(df[df.tipo.isin(["vara", "base"])][cols].round(3).to_string(index=False))

    print("\n--- APORTA EL FILTRO? (delta contra la MISMA base sin filtro) ---")
    ap = []
    for bn in bases:
        b0 = float(df.loc[df.estrategia == f"{bn} (sin filtro)", "cagr_ir"].iloc[0])
        s0 = float(df.loc[df.estrategia == f"{bn} (sin filtro)", "sharpe_ir"].iloc[0])
        sub = df[(df.tipo == "filtrada") & (df.base == bn)].copy()
        sub["delta_cagr_pp"] = (sub["cagr_ir"] - b0) * 100
        sub["delta_sharpe"] = sub["sharpe_ir"] - s0
        ap.append(sub)
    apo = pd.concat(ap)
    apo.to_csv(SALIDA / archivo.replace(".csv", "_aporte.csv"), index=False)
    c2 = ["estrategia", "delta_cagr_pp", "delta_sharpe", "vs_vara_pp", "min_tramo_pp"]
    print(apo.sort_values("delta_cagr_pp", ascending=False)[c2].head(10)
          .round(3).to_string(index=False))
    print("  ...")
    print(apo.sort_values("delta_cagr_pp")[c2].head(4).round(3).to_string(index=False))
    print(f"\n  filtros que MEJORAN el CAGR a igual riesgo: "
          f"{int((apo.delta_cagr_pp > 0).sum())} de {len(apo)}"
          f"  |  que mejoran el Sharpe: {int((apo.delta_sharpe > 0).sum())} de {len(apo)}")
    print(f"  filtradas que le ganan al 60/40 en los 3 tramos: "
          f"{int((apo.min_tramo_pp > 0).sum())} de {len(apo)}")
    return df


def filtros_placebo(base: pd.Series, semillas=(1, 2, 3)) -> dict:
    """
    Filtros FALSOS con la misma estructura temporal que `base`: misma cantidad
    de episodios en rojo, mismas duraciones, fechas al azar.

    Van en la misma tabla que los de verdad, sin marcarlos aparte en el calculo.
    Si un placebo queda entre los mejores, el ranking no esta midiendo la senal.
    """
    from afuera.agentes.macro.exp_5_permutacion import duraciones, senal_falsa
    largos = duraciones(~base.fillna(True).astype(bool))
    out = {}
    for s in semillas:
        rng = np.random.default_rng(1000 + s)
        out[f"PLACEBO azar #{s}"] = pd.Series(
            ~senal_falsa(len(base), largos, rng), index=base.index)
    return out


def main() -> None:
    # ------------------------------------------------------------- LARGO ----
    precios, macro = panel_largo()
    riesgo = ["ACCIONES", "BONO10"]
    bases = {
        "trend200": M.trend(precios[riesgo], 200).reindex(columns=precios.columns).fillna(0.0),
        "trend100": M.trend(precios[riesgo], 100).reindex(columns=precios.columns).fillna(0.0),
        "riskparity": M.risk_parity(precios[riesgo]).reindex(columns=precios.columns).fillna(0.0),
        "6040": M.pesos_fijos(precios, {"ACCIONES": 0.6, "BONO10": 0.4}),
    }
    filtros = {
        "curva>0": (macro["pendiente"] > 0).shift(1),
        "curva>0 s63": (macro["pendiente"].rolling(63).mean() > 0).shift(1),
        "curva>0.5 s21": (macro["pendiente"].rolling(21).mean() > 0.5).shift(1),
        "tasas bajan v252": (macro["y10a"] < macro["y10a"].rolling(252).mean()).shift(1),
    }
    filtros.update(filtros_placebo(filtros["curva>0.5 s21"]))
    bloque("LARGO 1970-2026 (S&P + bono 10a sinteticos)", precios, bases, filtros,
           {"ACCIONES": 0.6, "BONO10": 0.4}, "CASH", "t4_largo.csv")

    # ------------------------------------------------------------ CLASES ----
    cl = ["SPY", "EFA", "IEF", "TLT", "GLD", "DBC"]
    px = cargar({t: "" for t in cl + ["LQD", "^IRX", "^TNX"]})
    px["CASH"] = curva_efectivo(px["^IRX"])
    p = px[cl + ["CASH"]].dropna()
    pend = (px["^TNX"] - px["^IRX"]).reindex(p.index)
    tnx = px["^TNX"].reindex(p.index)
    lqd_ief = (px["LQD"] / px["IEF"]).reindex(p.index)

    bases2 = {
        "trend200": M.trend(p[cl], 200).reindex(columns=p.columns).fillna(0.0),
        "momXS 6m k2": M.momentum_xs(p[cl], 126, 2).reindex(columns=p.columns).fillna(0.0),
        "riskparity": M.risk_parity(p[cl]).reindex(columns=p.columns).fillna(0.0),
        "ens trend+mom+rp": M.ensemble(
            M.trend(p[cl], 200), M.momentum_xs(p[cl], 126, 3), M.risk_parity(p[cl])
        ).reindex(columns=p.columns).fillna(0.0),
        "6040": M.pesos_fijos(p, {"SPY": 0.6, "TLT": 0.4}),
    }
    filtros2 = {
        "curva>0": (pend > 0).shift(1),
        "curva>0.5 s21": (pend.rolling(21).mean() > 0.5).shift(1),
        "credito LQD/IEF v252": (lqd_ief > lqd_ief.rolling(252).mean()).shift(1),
        "tasas bajan v252": (tnx < tnx.rolling(252).mean()).shift(1),
    }
    filtros2.update(filtros_placebo(filtros2["curva>0.5 s21"]))
    bloque("CLASES 2006-2026 (los seis de afuera/ + efectivo)", p, bases2, filtros2,
           {"SPY": 0.6, "TLT": 0.4}, "CASH", "t4_clases.csv")


if __name__ == "__main__":
    main()
