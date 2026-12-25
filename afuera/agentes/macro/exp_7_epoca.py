"""
MACRO / TEST 7 - donde vive la significancia: la senal de la curva, evento por
evento y epoca por epoca.

El test 5 dijo algo que ninguna otra cosa en este proyecto habia dicho: la
pendiente de la curva le gana a su propio placebo con p = 0,002. El momento en
que se apaga la exposicion NO es arbitrario: lleva informacion.

Y el test 1 dijo que la ventaja por tramos es +4,40pp / +1,40pp / -0,88pp. O sea
que esa informacion existio y despues dejo de existir.

Las dos cosas no se contradicen: un p-valor calculado sobre 56 anios responde
"¿esto paso por azar?" y no responde "¿sigue pasando?". Este archivo separa esas
dos preguntas, que es la diferencia entre un hallazgo historico y una estrategia.

## Lo que se mide

1. **Los 11 episodios, uno por uno.** Fecha, duracion, cuanto rindio el 60/40
   durante el episodio, cuanto rindio el efectivo, y la diferencia. Es la tabla
   entera de evidencia: no hay 14.189 datos, hay 11 filas. Si la ventaja sale de
   dos o tres de ellas, la estrategia es una apuesta a que se repitan.

2. **La permutacion DENTRO de cada epoca.** Mismo test que el 5 pero corrido por
   separado en 1970-1988, 1988-2007 y 2007-2026. Un p-valor por tramo.

3. **La explicacion mecanica.** Cuanto pagaba la letra del Tesoro durante los
   episodios rojos de cada epoca. Si la ventaja era "cobrar 14% sin riesgo
   mientras todo lo demas se quemaba", entonces no es una senal macro: es el
   nivel de tasas, y ese nivel no volvio.

Correr: .venv/Scripts/python.exe -m afuera.agentes.macro.exp_7_epoca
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
from afuera.agentes.macro.exp_5_permutacion import (     # noqa: E402
    cagr_igual_riesgo, duraciones, senal_falsa)

warnings.filterwarnings("ignore")
SALIDA = Path(__file__).resolve().parent
N_PERM = 2000


def main() -> None:
    precios, macro = panel_largo()
    idx = precios.index
    R = precios.pct_change().fillna(0.0).values
    r_cash = precios["CASH"].pct_change().fillna(0.0).values
    col = {c: i for i, c in enumerate(precios.columns)}

    W_vara = M.pesos_fijos(precios, {"ACCIONES": 0.6, "BONO10": 0.4})
    eq_vara = pd.Series(C.simular_rapido(R, W_vara.values), index=idx)

    def pesos(verde: np.ndarray, cn: dict, cd: dict) -> np.ndarray:
        W = np.zeros((len(idx), R.shape[1]))
        for k, v in cn.items():
            W[verde, col[k]] += v
        for k, v in cd.items():
            W[~verde, col[k]] += v
        return W

    CN, CD = {"ACCIONES": 0.6, "BONO10": 0.4}, {"CASH": 1.0}

    # ============================================ 1) LOS EPISODIOS, UNO A UNO
    print("=== TEST 7A: LOS EPISODIOS DE CURVA PLANA/INVERTIDA, UNO POR UNO ===")
    print("(umbral 0,5 suavizado 21d: el que gano el test 1)\n")
    verde = (macro["pendiente"].rolling(21).mean().shift(1) > 0.5
             ).fillna(True).values.astype(bool)
    rojo = pd.Series(~verde, index=idx)
    g = rojo.ne(rojo.shift(1)).cumsum()

    filas = []
    for _, tramo in rojo.groupby(g):
        if not tramo.iloc[0]:
            continue
        a, b = tramo.index[0], tramo.index[-1]
        ret_6040 = float(eq_vara.loc[b] / eq_vara.loc[a] - 1)
        ret_cash = float(precios["CASH"].loc[b] / precios["CASH"].loc[a] - 1)
        filas.append({
            "inicio": a.date(), "fin": b.date(), "dias": len(tramo),
            "tasa_3m_media": float(macro["y3m"].loc[a:b].mean()),
            "ret_6040": ret_6040, "ret_efectivo": ret_cash,
            "gano_estar_afuera_pp": (ret_cash - ret_6040) * 100})
    dfe = pd.DataFrame(filas)
    dfe.to_csv(SALIDA / "t7_episodios.csv", index=False)
    print(dfe.round(3).to_string(index=False))
    ac = dfe[dfe.gano_estar_afuera_pp > 0]
    print(f"\n  episodios: {len(dfe)} | acerto (efectivo > 60/40) en {len(ac)} "
          f"({len(ac)/len(dfe):.0%})")
    print(f"  suma de aciertos {dfe[dfe.gano_estar_afuera_pp>0].gano_estar_afuera_pp.sum():+.1f}pp"
          f" | suma de errores {dfe[dfe.gano_estar_afuera_pp<0].gano_estar_afuera_pp.sum():+.1f}pp")
    print(f"  los 3 episodios mas grandes aportan "
          f"{dfe.gano_estar_afuera_pp.nlargest(3).sum():+.1f}pp de "
          f"{dfe.gano_estar_afuera_pp.sum():+.1f}pp totales "
          f"({dfe.gano_estar_afuera_pp.nlargest(3).sum()/dfe.gano_estar_afuera_pp.sum():.0%})")
    print("\n  Antes y despues de 1990:")
    dfe["ano"] = pd.to_datetime(dfe.inicio).dt.year
    for etiq, sub in (("1970-1989", dfe[dfe.ano < 1990]), ("1990-2026", dfe[dfe.ano >= 1990])):
        if len(sub):
            print(f"    {etiq}: {len(sub):2d} episodios | tasa 3m media "
                  f"{sub.tasa_3m_media.mean():5.2f}% | acierto "
                  f"{(sub.gano_estar_afuera_pp>0).mean():4.0%} | "
                  f"aporte total {sub.gano_estar_afuera_pp.sum():+6.1f}pp")

    # ==================================== 2) PERMUTACION DENTRO DE CADA EPOCA
    print("\n\n=== TEST 7B: PERMUTACION DENTRO DE CADA EPOCA ===")
    print("(el p-valor de 0,002 del test 5 es sobre los 56 anios juntos; aca se")
    print(" pregunta si la senal seguia funcionando en cada tramo por separado)\n")
    rng = np.random.default_rng(20260907)
    tramos = C.cortes(idx, 3) + [(idx[0], idx[-1])]
    etiquetas = ["tramo 1", "tramo 2", "tramo 3", "TODO 1970-2026"]

    filas = []
    for (a, b), et in zip(tramos, etiquetas):
        m = (idx >= a) & (idx <= b)
        Rs, rcs = R[m], r_cash[m]
        ns = int(m.sum())
        anos = (b - a).days / 365.25
        Wv = W_vara.values[m]
        eqv = C.simular_rapido(Rs, Wv)
        volv = float(np.diff(eqv).std() / eqv[:-1].std() if False else
                     (np.diff(eqv) / eqv[:-1]).std() * np.sqrt(lab.TRADING_DAYS))
        cagrv = float(eqv[-1] / eqv[0]) ** (1 / anos) - 1

        v = verde[m]
        largos = duraciones(pd.Series(~v, index=idx[m]))

        def corre(vv):
            W = np.zeros((ns, Rs.shape[1]))
            for k, val in CN.items():
                W[vv, col[k]] += val
            for k, val in CD.items():
                W[~vv, col[k]] += val
            return cagr_igual_riesgo(C.simular_rapido(Rs, W), rcs, anos, volv)

        real = (corre(v) - cagrv) * 100
        if len(largos) == 0:
            print(f"{et}: sin episodios rojos, nada que permutar")
            continue
        nulos = np.array([(corre(~senal_falsa(ns, largos, rng)) - cagrv) * 100
                          for _ in range(N_PERM)])
        p = float((nulos >= real).mean())
        filas.append({"epoca": et, "desde": a.date(), "hasta": b.date(),
                      "episodios": len(largos), "ventaja_pp": real,
                      "nulo_mediana_pp": float(np.median(nulos)),
                      "nulo_p95_pp": float(np.percentile(nulos, 95)), "p_valor": p})
        print(f"{et} ({a.date()} -> {b.date()}): {len(largos)} episodios")
        print(f"   ventaja real {real:+.2f}pp | falsas: mediana "
              f"{np.median(nulos):+.2f} p95 {np.percentile(nulos,95):+.2f} | "
              f"p = {p:.3f} -> "
              f"{'SIGNIFICATIVA' if p < 0.05 else 'NO distinguible del azar'}\n")
    dfp = pd.DataFrame(filas)
    dfp.to_csv(SALIDA / "t7_permutacion_epocas.csv", index=False)

    # ================================================ 3) LA EXPLICACION MECANICA
    print("\n=== TEST 7C: DE DONDE SALIA LA VENTAJA ===")
    r_est = pd.Series(C.simular_rapido(R, pesos(verde, CN, CD)),
                      index=idx).pct_change().fillna(0.0)
    r_vara = eq_vara.pct_change().fillna(0.0)
    dec = pd.DataFrame({"decada": (idx.year // 10) * 10,
                        "rojo": ~verde,
                        "tasa3m": macro["y3m"].values,
                        "dif": (r_est - r_vara).values}, index=idx)
    t = dec.groupby("decada").agg(
        dias=("rojo", "size"), pct_rojo=("rojo", "mean"),
        tasa3m_media=("tasa3m", "mean"),
        aporte_anual_pp=("dif", lambda x: x.mean() * lab.TRADING_DAYS * 100))
    t["tasa3m_en_rojo"] = dec[dec.rojo].groupby("decada").tasa3m.mean()
    print(t.round(2).to_string())
    t.to_csv(SALIDA / "t7_por_decada.csv")
    print("\n  `aporte_anual_pp` es la diferencia media diaria contra el 60/40,")
    print("  anualizada, SIN igualar riesgo: mide si la version con senal le saco")
    print("  ventaja en esa decada.")

    corr = np.corrcoef(t["tasa3m_en_rojo"].fillna(0), t["aporte_anual_pp"])[0, 1]
    print(f"\n  correlacion entre 'cuanto pagaba la letra en rojo' y 'cuanto aporto")
    print(f"  la senal en esa decada': {corr:+.2f} (n={len(t)} decadas)")


if __name__ == "__main__":
    main()
