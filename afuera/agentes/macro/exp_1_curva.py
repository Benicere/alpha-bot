"""
MACRO / TEST 1 - la pendiente de la curva de tasas como interruptor.

La hipotesis: cuando el rendimiento a 10 anios supera al de 3 meses (curva
normal) conviene estar en acciones; cuando se invierte (10a < 3m), el mercado
esta diciendo que espera recesion y conviene bonos o efectivo.

Es la senal macro mas estudiada que existe y el proyecto nunca la probo, porque
nunca uso informacion EXOGENA al activo operado. Todo lo que se probo -1.600
corridas- fue precio del activo contra su propio pasado.

## Como se evita el look-ahead

- El umbral es ECONOMICO y fijo a priori (pendiente < 0, < -0,5, < +0,5, < +1),
  nunca estadistico. Decir "invertida = por debajo de la mediana historica"
  seria usar 56 anios de futuro para clasificar 1975.
- La senal se calcula con el nivel de tasas hasta t-1 y los pesos resultantes
  se aplican al retorno de t+1 (`lab.simular` ya hace el segundo shift). O sea:
  se mira el cierre de ayer, se opera al cierre de hoy.
- El suavizado y el retardo son medias/desplazamientos hacia ATRAS.

## El retardo no es un parametro cualquiera

El hecho documentado no es "curva invertida = mercado cae manana": es "curva
invertida = recesion en 12 a 18 meses". Salirse el dia de la inversion es
salirse ~un anio antes de tiempo, y ese anio suele ser alcista. Por eso se
prueban retardos de 0 a 18 meses de forma SIMETRICA (retrasa tanto la salida
como la vuelta), que es la unica version implementable sin saber el futuro.

## Dos controles que el pre-registro anterior no tenia

1. **Signo invertido.** Se corre la misma familia al reves (defensiva cuando la
   curva es EMPINADA). Si la version al reves rinde parecido, la senal no tiene
   contenido economico: lo que manda es tener menos exposicion, no cuando.
2. **La ventaja se mide en los 3 sub-periodos, para las 360 configuraciones, no
   para el top-8.** Rankear por Sharpe crudo y despues mirar estabilidad solo de
   los mejores es elegir el ganador con el resultado a la vista. Aca la tabla
   completa sale a CSV con la ventaja por tramo de cada config.

Correr: .venv/Scripts/python.exe -m afuera.agentes.macro.exp_1_curva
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
from afuera.agentes.macro.datos_macro import panel_largo  # noqa: E402

warnings.filterwarnings("ignore")
SALIDA = Path(__file__).resolve().parent

CARTERAS = {
    "acciones": {"ACCIONES": 1.0},
    "6040":     {"ACCIONES": 0.6, "BONO10": 0.4},
    "bonos":    {"BONO10": 1.0},
    "efectivo": {"CASH": 1.0},
    "mixto_def": {"BONO10": 0.5, "CASH": 0.5},
}

UMBRALES = [-0.5, 0.0, 0.5, 1.0]          # puntos porcentuales, fijados a priori
SUAVIZADOS = [1, 21, 63]                  # dias de media movil de la pendiente
RETARDOS = [0, 63, 126, 252, 378]         # 0, 3m, 6m, 12m, 18m
COMBOS = [("acciones", "efectivo"), ("acciones", "bonos"),
          ("6040", "efectivo"), ("6040", "bonos"),
          ("acciones", "6040"), ("acciones", "mixto_def")]


def pesos_conmutador(precios: pd.DataFrame, verde: pd.Series,
                     c_normal: dict, c_defensiva: dict) -> pd.DataFrame:
    w = pd.DataFrame(0.0, index=precios.index, columns=precios.columns)
    en = verde.reindex(precios.index).fillna(False).astype(bool).values
    for k, v in c_normal.items():
        w.loc[en, k] += v
    for k, v in c_defensiva.items():
        w.loc[~en, k] += v
    return w


def senal_pendiente(macro: pd.DataFrame, umbral: float, suavizado: int,
                    retardo: int, invertir: bool = False) -> pd.Series:
    """True = cartera normal. Solo informacion pasada; dos shifts declarados."""
    p = macro["pendiente"].rolling(suavizado).mean().shift(1)
    verde = (p <= umbral) if invertir else (p > umbral)
    if retardo:
        verde = verde.shift(retardo)
    return verde.fillna(True)


def episodios(sig: pd.Series) -> list:
    """Fechas de arranque de cada episodio contiguo de `sig` en True."""
    s = sig.fillna(False).astype(bool)
    arranca = s & ~(s.shift(1).fillna(False).astype(bool))
    return list(s.index[arranca])


def main() -> None:
    precios, macro = panel_largo()
    cash = precios["CASH"]
    idx = precios.index
    anos = (idx[-1] - idx[0]).days / 365.25
    print("=== TEST 1: PENDIENTE DE LA CURVA ===")
    print(f"{len(precios)} ruedas | {idx[0].date()} -> {idx[-1].date()} | "
          f"{anos:.1f} anios\n")

    # ---------------------------------------------------- conteo de eventos --
    print("--- CUANTOS EVENTOS GENERA LA SENAL (episodios contiguos, no dias) ---")
    ev = []
    for u in UMBRALES:
        for s in SUAVIZADOS:
            e = C.eventos(~senal_pendiente(macro, u, s, 0))
            ev.append({"umbral": u, "suavizado": s, **e})
    dfe = pd.DataFrame(ev)
    print(dfe.round(3).to_string(index=False))
    dfe.to_csv(SALIDA / "t1_eventos.csv", index=False)

    inv = ~senal_pendiente(macro, 0.0, 21, 0)
    arr = episodios(inv)
    print(f"\n  Inversiones (pendiente<0, suavizada 21d): {len(arr)} episodios en "
          f"{anos:.0f} anios")
    print("  arrancan:", ", ".join(str(f.date()) for f in arr))

    # ------------------------------------------------------------ el grid ----
    varas = {
        "VARA 60/40": M.pesos_fijos(precios, {"ACCIONES": 0.6, "BONO10": 0.4}),
        "hold acciones": M.pesos_fijos(precios, {"ACCIONES": 1.0}),
        "hold bonos": M.pesos_fijos(precios, {"BONO10": 1.0}),
        "hold efectivo": M.pesos_fijos(precios, {"CASH": 1.0}),
    }
    curvas = {k: lab.simular(precios, v)[0] for k, v in varas.items()}
    vol_obj = lab.metricas(curvas["VARA 60/40"])["vol"]
    tramos = C.cortes(idx, 3)

    def ventaja_por_tramo(cur: pd.Series) -> dict:
        out = {}
        for j, (a, b) in enumerate(tramos, 1):
            sc = cash.loc[a:b] / cash.loc[a:b].iloc[0]
            v = curvas["VARA 60/40"].loc[a:b]
            v = v / v.iloc[0]
            mv = lab.metricas(v)
            e_str, _ = C.escalar_a_vol(cur.loc[a:b] / cur.loc[a:b].iloc[0], sc, mv["vol"])
            out[f"t{j}_pp"] = (lab.metricas(e_str)["cagr"] - mv["cagr"]) * 100
        return out

    filas = []
    for nombre, cur in curvas.items():
        esc, f = C.escalar_a_vol(cur, cash, vol_obj)
        m, mi = lab.metricas(cur), lab.metricas(esc)
        filas.append({"estrategia": nombre, "tipo": "vara", "signo": "-",
                      "cagr": m["cagr"], "sharpe": m["sharpe"], "max_dd": m["max_dd"],
                      "vol": m["vol"], "factor": f, "cagr_ir": mi["cagr"],
                      "sharpe_ir": mi["sharpe"], "dd_ir": mi["max_dd"],
                      **ventaja_por_tramo(cur)})

    guardadas = {}
    for signo, invertir in (("directo", False), ("INVERTIDO", True)):
        for cn, cd in COMBOS:
            for u in UMBRALES:
                for s in SUAVIZADOS:
                    for r in RETARDOS:
                        verde = senal_pendiente(macro, u, s, r, invertir)
                        w = pesos_conmutador(precios, verde, CARTERAS[cn], CARTERAS[cd])
                        cur, _ = lab.simular(precios, w)
                        nom = f"{cn}/{cd} u{u} s{s} r{r}"
                        if signo == "directo":
                            guardadas[nom] = cur
                        esc, f = C.escalar_a_vol(cur, cash, vol_obj)
                        m, mi = lab.metricas(cur), lab.metricas(esc)
                        filas.append({
                            "estrategia": nom, "tipo": "curva", "signo": signo,
                            "normal": cn, "defensiva": cd, "umbral": u,
                            "suavizado": s, "retardo": r,
                            "pct_verde": float(verde.reindex(idx).mean()),
                            "cambios": C.n_cambios(w),
                            "cagr": m["cagr"], "sharpe": m["sharpe"],
                            "max_dd": m["max_dd"], "vol": m["vol"],
                            "factor": f, "cagr_ir": mi["cagr"],
                            "sharpe_ir": mi["sharpe"], "dd_ir": mi["max_dd"],
                            **ventaja_por_tramo(cur)})

    df = pd.DataFrame(filas)
    base_ir = float(df.loc[df.estrategia == "VARA 60/40", "cagr_ir"].iloc[0])
    df["vs_vara_pp"] = (df["cagr_ir"] - base_ir) * 100
    df["min_tramo_pp"] = df[["t1_pp", "t2_pp", "t3_pp"]].min(axis=1)
    df.to_csv(SALIDA / "t1_grid.csv", index=False)
    n = int((df.tipo == "curva").sum())
    print(f"\n--- {n} configuraciones ({n//2} directas + {n//2} de control invertido) ---")

    print("\n--- LAS VARAS (56 anios, crudo) ---")
    print(df[df.tipo == "vara"][["estrategia", "cagr", "sharpe", "max_dd", "vol"]]
          .round(4).to_string(index=False))
    print("  (el Sharpe del efectivo no significa nada: vol ~0. Esta como referencia "
          "de cuanto rindio\n   no hacer nada, que en este periodo fue 4,5% anual.)")

    d = df[(df.tipo == "curva") & (df.signo == "directo")]
    cols = ["estrategia", "cagr_ir", "sharpe_ir", "dd_ir", "vs_vara_pp",
            "t1_pp", "t2_pp", "t3_pp", "min_tramo_pp", "cambios"]

    print("\n--- TOP 15 POR VENTAJA A IGUAL RIESGO vs 60/40 (56 anios completos) ---")
    print(d.sort_values("vs_vara_pp", ascending=False)[cols].head(15)
          .round(3).to_string(index=False))

    print("\n--- TOP 10 POR LA VENTAJA EN EL PEOR TRAMO (la vara que importa) ---")
    print(d.sort_values("min_tramo_pp", ascending=False)[cols].head(10)
          .round(3).to_string(index=False))
    print(f"\n  configs con ventaja > 0 en los TRES tramos: "
          f"{int((d.min_tramo_pp > 0).sum())} de {len(d)}")

    # ------------------------------------------------- control de signo ------
    print("\n--- CONTROL: LA MISMA FAMILIA CON EL SIGNO INVERTIDO ---")
    inv_d = df[(df.tipo == "curva") & (df.signo == "INVERTIDO")]
    print(f"  directo   : mejor vs_vara {d.vs_vara_pp.max():+.2f}pp | "
          f"mediana {d.vs_vara_pp.median():+.2f}pp | "
          f"positivas {(d.vs_vara_pp > 0).mean():.0%}")
    print(f"  INVERTIDO : mejor vs_vara {inv_d.vs_vara_pp.max():+.2f}pp | "
          f"mediana {inv_d.vs_vara_pp.median():+.2f}pp | "
          f"positivas {(inv_d.vs_vara_pp > 0).mean():.0%}")
    print("  Si el invertido rinde parecido, la senal no tiene contenido: lo que")
    print("  manda es la exposicion promedio, no el momento en que se cambia.")

    # ---------------------------------------------------------- bootstrap ---
    print("\n--- BOOTSTRAP (bloques, 5.000 anios sinteticos, a igual riesgo) ---")
    mejores = list(d.sort_values("vs_vara_pp", ascending=False).estrategia.head(3))
    for nombre in ["VARA 60/40", "hold acciones"] + mejores:
        cur = curvas.get(nombre, guardadas.get(nombre))
        esc, _ = C.escalar_a_vol(cur, cash, vol_obj)
        b = lab.bootstrap(esc)
        print(f"  {nombre:32s} P(ruina50%) {b['p_ruina50']:6.2%}  "
              f"P(anio neg) {b['p_year_neg']:6.2%}  mediana anual {b['ret_p50']:+6.2%}")


if __name__ == "__main__":
    main()
