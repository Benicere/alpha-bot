"""
MACRO / TEST 5 - la prueba que decide: 11 eventos, ¿significan algo?

La curva de tasas se invirtio 11 veces en 57 anios. Cualquier estrategia
construida sobre eso tiene, como maximo, 11 observaciones independientes - no
las 14.189 ruedas que aparecen en el backtest. Un Sharpe calculado sobre 14.189
dias correlacionados dentro de 11 episodios miente sobre su propia precision, y
el proyecto ya mato estrategias por exactamente esto ("edge sin frecuencia").

## La prueba

Se genera una senal FALSA con la misma estructura temporal que la verdadera:
misma cantidad de episodios en rojo y las mismas duraciones, pero colocados en
fechas al azar. Se corre la misma estrategia con esa senal falsa. Dos mil veces.

Si la senal verdadera no queda en el 5% superior de las falsas, entonces todo lo
que se midio se consigue igual apagando la exposicion en fechas arbitrarias - y
lo que estaba funcionando era tener menos riesgo o tener suerte con la epoca, no
saber en que regimen estamos.

Es el equivalente honesto del control con placebo. La alternativa -mirar el
Sharpe y decir "0,90, lindo"- es lo que hace que un backtest de 11 eventos
parezca un descubrimiento.

## Por que permutar por bloques y no por dias

Barajar dias sueltos destruiria el clustering y produciria una senal falsa que
prende y apaga 1.800 veces: mucho mas cara en costos y mucho mas diversificada
en el tiempo que la real. La comparacion seria trampa a favor de la verdadera.
Permutar EPISODIOS COMPLETOS conserva la estructura y solo aleatoriza el CUANDO,
que es exactamente la hipotesis que se quiere probar.

## Que se compara

La ventaja de CAGR a igual riesgo contra el 60/40, que es la unica vara que
importa. No el Sharpe crudo: una estrategia que pasa 23% del tiempo en efectivo
tiene menos volatilidad por construccion y su Sharpe sube sin que eso sea
ninguna habilidad.

Correr: .venv/Scripts/python.exe -m afuera.agentes.macro.exp_5_permutacion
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
N_PERM = 2000


def duraciones(sig: pd.Series) -> list[int]:
    """Largo de cada episodio contiguo en True."""
    s = sig.fillna(False).astype(bool)
    g = s.ne(s.shift(1)).cumsum()
    return [len(x) for k, x in s.groupby(g) if x.iloc[0]]


def senal_falsa(n: int, largos: list[int], rng) -> np.ndarray:
    """Coloca episodios de los mismos largos en posiciones al azar, sin solaparse."""
    out = np.zeros(n, dtype=bool)
    for L in sorted(largos, reverse=True):
        for _ in range(300):
            i = int(rng.integers(0, max(1, n - L)))
            if not out[max(0, i - 1):i + L + 1].any():
                out[i:i + L] = True
                break
    return out


def cagr_igual_riesgo(eq: np.ndarray, r_cash: np.ndarray, anos: float,
                      vol_obj: float) -> float:
    """CAGR de la curva llevada a `vol_obj` mezclando con la letra del Tesoro."""
    r = np.diff(eq) / eq[:-1]
    vol = r.std() * np.sqrt(lab.TRADING_DAYS)
    if vol <= 0:
        return np.nan
    f = vol_obj / vol
    rc = r_cash[1:]
    r_esc = rc + f * (r - rc)
    if f > 1.0:
        r_esc = r_esc - C.SPREAD_CORRETAJE * (f - 1.0) / lab.TRADING_DAYS
    return float(np.prod(1.0 + r_esc) ** (1.0 / anos) - 1.0)


def main() -> None:
    precios, macro = panel_largo()
    idx = precios.index
    n, anos = len(idx), (idx[-1] - idx[0]).days / 365.25
    R = precios.pct_change().fillna(0.0).values
    r_cash = precios["CASH"].pct_change().fillna(0.0).values
    col = {c: i for i, c in enumerate(precios.columns)}

    W_vara = M.pesos_fijos(precios, {"ACCIONES": 0.6, "BONO10": 0.4})
    dif = C.verificar_paridad(precios, W_vara)
    eq_vara = C.simular_rapido(R, W_vara.values)
    mv = lab.metricas(pd.Series(eq_vara, index=idx))
    vol_obj, cagr_vara = mv["vol"], mv["cagr"]

    print("=== TEST 5: PERMUTACION DE LA SENAL MACRO ===")
    print(f"{n} ruedas | {idx[0].date()} -> {idx[-1].date()} | {anos:.1f} anios")
    print(f"paridad motor rapido vs lab.simular: {dif:.1e} (debe ser ~0)")
    print(f"VARA 60/40: CAGR {cagr_vara:.2%} | Sharpe {mv['sharpe']:.3f} | "
          f"vol {vol_obj:.2%}\n")

    casos = [
        ("6040|efectivo curva>0.5 s21 (mejor del test 1)", 0.5, 21,
         {"ACCIONES": 0.6, "BONO10": 0.4}, {"CASH": 1.0}),
        ("6040|efectivo curva>0 s63", 0.0, 63,
         {"ACCIONES": 0.6, "BONO10": 0.4}, {"CASH": 1.0}),
        ("6040|efectivo curva>0 s21 (canonica)", 0.0, 21,
         {"ACCIONES": 0.6, "BONO10": 0.4}, {"CASH": 1.0}),
        ("6040|bonos curva>0.5 s21", 0.5, 21,
         {"ACCIONES": 0.6, "BONO10": 0.4}, {"BONO10": 1.0}),
        ("acciones|efectivo curva>0 s21", 0.0, 21, {"ACCIONES": 1.0}, {"CASH": 1.0}),
    ]

    def correr(verde: np.ndarray, cn: dict, cd: dict) -> float:
        W = np.zeros((n, R.shape[1]))
        for k, v in cn.items():
            W[verde, col[k]] += v
        for k, v in cd.items():
            W[~verde, col[k]] += v
        return cagr_igual_riesgo(C.simular_rapido(R, W), r_cash, anos, vol_obj)

    filas = []
    rng = np.random.default_rng(20260907)
    for nombre, u, s, cn, cd in casos:
        verde = (macro["pendiente"].rolling(s).mean().shift(1) > u
                 ).fillna(True).values.astype(bool)
        largos = duraciones(pd.Series(~verde, index=idx))
        vent_real = (correr(verde, cn, cd) - cagr_vara) * 100

        nulos = np.array([(correr(~senal_falsa(n, largos, rng), cn, cd) - cagr_vara) * 100
                          for _ in range(N_PERM)])
        p = float((nulos >= vent_real).mean())
        filas.append({"config": nombre, "episodios": len(largos),
                      "ventaja_real_pp": vent_real,
                      "nulo_mediana_pp": float(np.median(nulos)),
                      "nulo_p95_pp": float(np.percentile(nulos, 95)),
                      "nulo_max_pp": float(nulos.max()), "p_valor": p})
        print(f"{nombre}")
        print(f"   episodios en rojo: {len(largos)}   ventaja real: {vent_real:+.2f}pp")
        print(f"   {N_PERM} senales falsas: mediana {np.median(nulos):+.2f}pp | "
              f"p95 {np.percentile(nulos,95):+.2f}pp | max {nulos.max():+.2f}pp")
        print(f"   p = {p:.3f}  ->  "
              f"{'SIGNIFICATIVA al 5%' if p < 0.05 else 'NO distinguible del azar'}\n")

    df = pd.DataFrame(filas)
    df.to_csv(SALIDA / "t5_permutacion.csv", index=False)
    print(df.round(3).to_string(index=False))
    print(f"\n  configs significativas al 5%: {int((df.p_valor < 0.05).sum())} de {len(df)}")
    print("  (con 5 pruebas, esperar ~0,25 falsos positivos por azar)")


if __name__ == "__main__":
    main()
