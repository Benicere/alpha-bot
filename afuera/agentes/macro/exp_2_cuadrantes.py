"""
MACRO / TEST 2 - cuadrantes de crecimiento e inflacion ("all weather").

La idea de Bridgewater: no hay una cartera buena, hay cuatro estados del mundo
(crecimiento arriba/abajo x inflacion arriba/abajo) y cada uno tiene su activo
ganador. Acciones cuando crece y no hay inflacion, bonos cuando se enfria,
materias primas y oro cuando la inflacion sube.

## El agujero por el que se cuela el look-ahead, y como se tapa

Decir "en el cuadrante de inflacion alta conviene el oro" es trivial si uno mira
los 56 anios completos y despues arma la cartera. Eso no es una estrategia: es
describir el pasado. La version honesta exige que la asignacion de CADA
cuadrante se derive unicamente de datos anteriores al dia que se opera.

Aca la cartera de cada cuadrante se recalcula cada mes con una ventana
EXPANSIVA: se toman todos los dias anteriores clasificados en el cuadrante
vigente, se mide como le fue a cada activo en ESOS dias, y se compra el mejor
(o los mejores k). Antes de acumular `burn_in` anios de historia no se opera la
senal: se queda en la cartera neutral. En 1970 el modelo no sabe nada y se
comporta como si no supiera nada.

Es la diferencia entre "el oro anduvo bien en los 70" (cierto y sin valor) y
"en 1975 el modelo ya podia saber que el oro anda bien en este estado del
mundo con los datos de 1970-1974" (que es lo que se mide aca).

## Dos versiones, porque los datos no dan para una sola

- LARGA (1970-2026, 56 anios): los ejes salen de las tasas, que es lo unico que
  existe desde 1970. Eje inflacion = rendimiento a 10 anios contra su media de
  un anio (las tasas nominales suben cuando el mercado espera mas inflacion).
  Eje crecimiento = pendiente de la curva contra cero. Activos: acciones, bono
  a 10 anios, efectivo. Sin oro (GLD nace en 2004) - limitacion declarada, y
  es justo el activo que mas deberia importar en el cuadrante inflacionario.

- MODERNA (2004-2026, 22 anios): los ejes salen del mercado directamente. Eje
  inflacion = TIP contra IEF (el breakeven, que es literalmente la inflacion
  que el mercado esta cotizando). Eje crecimiento = LQD contra IEF (el spread
  de credito, proxy del apetito por riesgo). Activos: SPY, TLT, IEF, GLD, DBC,
  efectivo. Es el test que la teoria pide, con la muestra corta que la teoria
  no tiene.

Correr: .venv/Scripts/python.exe -m afuera.agentes.macro.exp_2_cuadrantes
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
from afuera.agentes.macro import comun as C               # noqa: E402
from afuera.agentes.macro.datos_macro import (            # noqa: E402
    panel_largo, panel_moderno)

warnings.filterwarnings("ignore")
SALIDA = Path(__file__).resolve().parent


def clasificar(eje_a: pd.Series, eje_b: pd.Series) -> pd.Series:
    """Cuadrante 0..3 a partir de dos ejes booleanos (ya desplazados)."""
    return (eje_a.astype(int) * 2 + eje_b.astype(int))


def asignacion_rodante(precios: pd.DataFrame, cuadrante: pd.Series,
                       k: int = 2, burn_in_anios: float = 5.0,
                       cada: int = 21, neutral: dict | None = None
                       ) -> tuple[pd.DataFrame, dict]:
    """
    Pesos objetivo: los k activos que MEJOR anduvieron historicamente en el
    cuadrante vigente, usando SOLO datos anteriores al dia de la decision.

    Se recalcula cada `cada` ruedas (por costo de computo, no por sofisticacion)
    y se sostiene en el medio. Antes del burn-in, cartera neutral.
    """
    rets = precios.pct_change().fillna(0.0)
    cuad = cuadrante.reindex(precios.index).ffill()
    n = len(precios)
    burn = int(burn_in_anios * 252)
    w = pd.DataFrame(0.0, index=precios.index, columns=precios.columns)

    neutral = neutral or {c: 1.0 / len(precios.columns) for c in precios.columns}
    for c, v in neutral.items():
        w.iloc[:burn, w.columns.get_loc(c)] = v

    elegidos, decisiones = [], 0
    ultimo = None
    for i in range(burn, n):
        if (i - burn) % cada == 0 or ultimo is None:
            q = cuad.iloc[i - 1]                      # cuadrante de AYER
            hist = cuad.iloc[:i - 1] == q             # dias pasados del mismo tipo
            if hist.sum() < 60:                       # sin muestra: neutral
                ultimo = pd.Series(neutral).reindex(precios.columns).fillna(0.0)
            else:
                sub = rets.iloc[:i - 1][hist.values]
                mu = sub.mean() * 252
                sd = sub.std() * np.sqrt(252)
                score = mu / sd.replace(0, np.nan)     # Sharpe historico del cuadrante
                mejores = score.nlargest(k).index
                ultimo = pd.Series(0.0, index=precios.columns)
                ultimo[mejores] = 1.0 / k
                elegidos.append({"fecha": precios.index[i], "cuadrante": int(q),
                                 "activos": "+".join(sorted(mejores))})
            decisiones += 1
        w.iloc[i] = ultimo.values
    return w, {"decisiones": decisiones, "elegidos": pd.DataFrame(elegidos)}


def bloque(nombre: str, precios: pd.DataFrame, eje_infl: pd.Series,
           eje_crec: pd.Series, varas: dict, cash: pd.Series,
           burn_in: float) -> None:
    print(f"\n{'='*74}\n=== {nombre} ===")
    anos = (precios.index[-1] - precios.index[0]).days / 365.25
    print(f"{len(precios)} ruedas | {precios.index[0].date()} -> "
          f"{precios.index[-1].date()} | {anos:.1f} anios | "
          f"activos: {', '.join(precios.columns)}")

    cuad = clasificar(eje_infl, eje_crec)
    print("\n--- cuantos EVENTOS genera cada eje (episodios, no dias) ---")
    for eje, s in (("inflacion arriba", eje_infl), ("crecimiento arriba", eje_crec)):
        e = C.eventos(s)
        print(f"  {eje:20s} episodios {e['n_episodios']:4d} | "
              f"{e['pct_tiempo']:5.1%} del tiempo | "
              f"mediana {e['duracion_mediana_d']:.0f}d")
    cambios_cuad = int((cuad != cuad.shift(1)).sum())
    print(f"  cambios de CUADRANTE: {cambios_cuad} en {anos:.0f} anios "
          f"({cambios_cuad/anos:.1f}/anio)")
    print("  reparto del tiempo:", {int(k): f"{v:.0%}"
                                    for k, v in cuad.value_counts(normalize=True)
                                    .sort_index().items()})

    curvas = {k: lab.simular(precios, v)[0] for k, v in varas.items()}
    filas = [C.fila(k, v, {"tipo": "vara"}) for k, v in curvas.items()]

    for k in (1, 2, 3):
        w, info = asignacion_rodante(precios, cuad, k=k, burn_in_anios=burn_in)
        cur, _ = lab.simular(precios, w)
        nom = f"cuadrantes k{k}"
        curvas[nom] = cur
        filas.append(C.fila(nom, cur, {"tipo": "cuadrante", "k": k,
                                       "cambios": C.n_cambios(w)}))
        if k == 2 and len(info["elegidos"]):
            eleg = info["elegidos"]
            print(f"\n  que eligio el modelo k=2 por cuadrante (rodante):")
            for q, g in eleg.groupby("cuadrante"):
                top = g.activos.value_counts().head(3)
                print(f"    cuadrante {q}: " +
                      ", ".join(f"{a} ({c/len(g):.0%})" for a, c in top.items()))

    df = pd.DataFrame(filas)
    print("\n--- CRUDO ---")
    print(df[["estrategia", "cagr", "sharpe", "max_dd", "vol"]]
          .round(4).to_string(index=False))

    vara = "VARA 60/40"
    print("\n--- A IGUAL RIESGO QUE EL 60/40 ---")
    t = C.tabla_igual_riesgo(curvas, vara, cash)
    C.imprimir(t, n=20)
    t.to_csv(SALIDA / f"t2_{nombre.split()[0].lower()}_igual_riesgo.csv", index=False)

    print("\n--- ESTABILIDAD: 3 SUB-PERIODOS (pp de CAGR vs 60/40, igual riesgo) ---")
    sp = C.subperiodos(curvas, vara, cash, n=3)
    piv = sp.pivot(index="estrategia", columns="tramo", values="vs_vara_pp")
    piv["min"] = piv.min(axis=1)
    print(piv.sort_values("min", ascending=False).round(2).to_string())
    sp.to_csv(SALIDA / f"t2_{nombre.split()[0].lower()}_subperiodos.csv", index=False)


def main() -> None:
    # ------------------------------------------------------------- LARGA ----
    precios, macro = panel_largo()
    infl = (macro["y10a"] > macro["y10a"].rolling(252).mean()).shift(1).fillna(False)
    crec = (macro["pendiente"] > 0).shift(1).fillna(False)
    varas = {
        "VARA 60/40": M.pesos_fijos(precios, {"ACCIONES": 0.6, "BONO10": 0.4}),
        "hold acciones": M.pesos_fijos(precios, {"ACCIONES": 1.0}),
        "equipeso": M.hold(precios),
    }
    bloque("LARGA 1970-2026 (tasas como ejes)", precios, infl, crec,
           varas, precios["CASH"], burn_in=5.0)

    # ------------------------------------------------------------ MODERNA ---
    px, mac = panel_moderno(["SPY", "TLT", "IEF", "GLD", "DBC", "TIP", "LQD"])
    activos = ["SPY", "TLT", "IEF", "GLD", "DBC", "CASH"]
    breakeven = px["TIP"] / px["IEF"]
    credito = px["LQD"] / px["IEF"]
    infl2 = (breakeven > breakeven.rolling(126).mean()).shift(1).fillna(False)
    crec2 = (credito > credito.rolling(126).mean()).shift(1).fillna(False)
    p2 = px[activos]
    varas2 = {
        "VARA 60/40": M.pesos_fijos(p2, {"SPY": 0.6, "TLT": 0.4}),
        "hold SPY": M.pesos_fijos(p2, {"SPY": 1.0}),
        "equipeso": M.hold(p2, ["SPY", "TLT", "IEF", "GLD", "DBC"]),
        "riskparity": M.risk_parity(p2[["SPY", "TLT", "IEF", "GLD", "DBC"]])
            .reindex(columns=p2.columns).fillna(0.0),
    }
    bloque("MODERNA 2006-2026 (breakeven y credito como ejes)", p2, infl2, crec2,
           varas2, p2["CASH"], burn_in=4.0)


if __name__ == "__main__":
    main()
