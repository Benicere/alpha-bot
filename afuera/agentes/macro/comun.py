"""
MACRO - herramientas comunes: igual riesgo, sub-periodos, conteo de eventos.

Tres decisiones de metodo que estan aca y no dispersas en cada test, porque si
cambian tienen que cambiar en todos lados a la vez.

**1. Igual riesgo se hace contra el efectivo del momento, no con un 2% fijo.**
`ronda3.py` cobraba 2% anual sobre la parte prestada. En 2006-2026 eso es
razonable. En 1981, cuando la letra a 3 meses pagaba 14%, es un regalo de 12
puntos anuales a cualquier estrategia apalancada, y un castigo equivalente a
cualquiera que se desapalanque (porque el capital ocioso rendiria 0 en vez de
14%). Sobre 56 anios ese error decide el resultado. Aca:

    r_escalado = r_efectivo + factor * (r_estrategia - r_efectivo)

que es la definicion de libro. Con factor<1 el sobrante va a letras y COBRA la
tasa; con factor>1 se pide prestado y PAGA la tasa mas un diferencial de
corretaje. Es la misma formula en las dos direcciones, sin casos especiales.

**2. Un "evento" es un episodio, no un dia.** La curva estuvo invertida 1.797
dias desde 1970. Eso NO son 1.797 observaciones independientes: son un punado
de episodios de varios meses cada uno. Contar dias en vez de episodios es la
forma mas comun de inflar la significancia de una senal macro, y el proyecto ya
mato estrategias por "edge sin frecuencia".

**3. La estabilidad se mide sobre la VENTAJA, no sobre el resultado absoluto.**
Es la leccion textual que dejo escrita `REGISTRO.md` despues de que el criterio
3 del pre-registro dejara pasar lo que debia matar. Aca `subperiodos()` devuelve
siempre la vara al lado y la diferencia, no el CAGR suelto.
"""

from __future__ import annotations

import sys
from pathlib import Path

import numpy as np
import pandas as pd

RAIZ = Path(__file__).resolve().parents[3]
if str(RAIZ) not in sys.path:
    sys.path.insert(0, str(RAIZ))

from afuera import lab                    # noqa: E402

SPREAD_CORRETAJE = 0.005     # 0,5% anual sobre lo prestado, por encima de la letra


# ------------------------------------------------------------ igual riesgo ---
def escalar_a_vol(curva: pd.Series, cash: pd.Series, vol_objetivo: float,
                  spread: float = SPREAD_CORRETAJE) -> tuple[pd.Series, float]:
    """
    Lleva `curva` a `vol_objetivo` mezclando con efectivo (o pidiendo prestado).

    Devuelve (curva_escalada, factor). El factor es constante en todo el periodo
    -no es una estrategia de vol targeting, es la normalizacion de riesgo que
    permite comparar dos cosas en la misma vara.
    """
    r = curva.pct_change().fillna(0.0)
    rc = cash.reindex(curva.index).pct_change().fillna(0.0)
    vol = float(r.std() * np.sqrt(lab.TRADING_DAYS))
    if vol <= 0:
        return curva, 1.0
    f = vol_objetivo / vol
    r_esc = rc + f * (r - rc)
    if f > 1.0:
        r_esc = r_esc - spread * (f - 1.0) / lab.TRADING_DAYS
    return (1.0 + r_esc).cumprod(), f


def fila(nombre: str, curva: pd.Series, extra: dict | None = None) -> dict:
    m = lab.metricas(curva)
    return {"estrategia": nombre, **(extra or {}), **m}


def tabla_igual_riesgo(curvas: dict[str, pd.Series], vara: str,
                       cash: pd.Series) -> pd.DataFrame:
    """Todas las curvas llevadas a la volatilidad de `vara`."""
    vol_obj = lab.metricas(curvas[vara])["vol"]
    filas = []
    for nombre, c in curvas.items():
        esc, f = escalar_a_vol(c, cash, vol_obj)
        m = lab.metricas(esc)
        filas.append({"estrategia": nombre, "factor": f, "cagr": m["cagr"],
                      "sharpe": m["sharpe"], "max_dd": m["max_dd"],
                      "vol": m["vol"], "calmar": m["calmar"]})
    df = pd.DataFrame(filas)
    base = float(df.loc[df.estrategia == vara, "cagr"].iloc[0])
    df["vs_vara_pp"] = (df["cagr"] - base) * 100
    return df.sort_values("cagr", ascending=False).reset_index(drop=True)


# ------------------------------------------------------------ sub-periodos ---
def cortes(idx: pd.DatetimeIndex, n: int = 3) -> list[tuple]:
    """Parte el indice en n tramos de igual cantidad de ruedas."""
    bordes = np.linspace(0, len(idx) - 1, n + 1).astype(int)
    return [(idx[bordes[i]], idx[bordes[i + 1]]) for i in range(n)]


def subperiodos(curvas: dict[str, pd.Series], vara: str, cash: pd.Series,
                n: int = 3) -> pd.DataFrame:
    """
    CAGR a igual riesgo de cada estrategia en cada tramo, con la vara al lado.

    La columna que importa es `vs_vara_pp`: si la ventaja no esta en TODOS los
    tramos, la estrategia esta muerta aunque el CAGR absoluto sea positivo en
    todos. Eso es lo que el criterio 3 del pre-registro anterior no pedia.
    """
    idx = curvas[vara].index
    filas = []
    for ini, fin in cortes(idx, n):
        sub = {k: (v.loc[ini:fin] / v.loc[ini:fin].iloc[0]) for k, v in curvas.items()}
        sub_cash = cash.loc[ini:fin] / cash.loc[ini:fin].iloc[0]
        t = tabla_igual_riesgo(sub, vara, sub_cash)
        t["tramo"] = f"{ini.date()}..{fin.date()}"
        filas.append(t)
    return pd.concat(filas, ignore_index=True)


# --------------------------------------------------------------- eventos ----
def eventos(sig: pd.Series) -> dict:
    """
    Cuenta EPISODIOS contiguos de senal encendida, no dias.

    `sig` es booleana. Devuelve cuantas veces se prendio, cuanto duro cada vez y
    que fraccion del tiempo estuvo prendida. Si `n_episodios` < 20, cualquier
    conclusion sobre esta senal es anecdota, y hay que decirlo con esas letras.
    """
    s = sig.fillna(False).astype(bool)
    cambio = s.ne(s.shift(1)).cumsum()
    grupos = s.groupby(cambio)
    largos = [len(g) for k, g in grupos if g.iloc[0]]
    return {"n_episodios": len(largos),
            "dias_prendida": int(s.sum()),
            "pct_tiempo": float(s.mean()),
            "duracion_mediana_d": float(np.median(largos)) if largos else 0.0,
            "duracion_max_d": int(max(largos)) if largos else 0}


def n_cambios(w: pd.DataFrame) -> int:
    """Cuantas veces cambio efectivamente la cartera objetivo."""
    d = (w.diff().abs().sum(axis=1) > 1e-9)
    return int(d.sum())


# ------------------------------------------------------------------ varios ---
def imprimir(df: pd.DataFrame, cols: list[str] | None = None, n: int = 20) -> None:
    cols = cols or ["estrategia", "factor", "cagr", "sharpe", "max_dd", "vs_vara_pp"]
    cols = [c for c in cols if c in df.columns]
    print(df[cols].head(n).round(4).to_string(index=False))


# ------------------------------------------------- motor rapido (permutar) ---
def simular_rapido(rets: np.ndarray, W: np.ndarray,
                   cost_per_side: float = lab.COST_PER_SIDE) -> np.ndarray:
    """
    Reproduccion VECTORIZADA de `lab.simular` para el caso rebalanceo diario
    sin vol targeting. Existe solo porque las pruebas de permutacion necesitan
    miles de corridas y el motor original tiene un bucle en Python.

    NO se usa sin la verificacion de abajo. El proyecto tiene seis casos
    documentados de "una herramienta parecida a la validada que no era la
    validada"; escribir un segundo motor sin probar que da lo mismo seria el
    septimo, y esta vez a proposito.

    La equivalencia es exacta, no aproximada: con `rebalance=1` el motor
    original fija `w = tw[i]` en cada barra, asi que los pesos que multiplican
    al retorno de i son siempre `tw[i-1]`, y el unico termino que depende del
    estado anterior es el arrastre de los pesos para calcular el turnover.
    """
    # w_prev[i] son los pesos que multiplican al retorno de la barra i. El motor
    # original arranca con la cartera VACIA: en la barra 1 todavia no habia
    # comprado nada (fija w=tw[1] recien al final de esa barra). Poner W[0] ahi
    # -que es lo natural y lo que hizo la primera version- adelanta un dia toda
    # la serie y rompe la paridad. La verificacion lo agarro en el primer
    # intento; sin ella habria pasado como buena.
    w_prev = np.zeros_like(W)
    w_prev[2:] = W[1:-1]
    growth = 1.0 + np.einsum("ij,ij->i", w_prev, rets)
    growth[0] = 1.0
    drift = w_prev * (1.0 + rets) / growth[:, None]
    turnover = np.abs(W - drift).sum(axis=1)
    factor = growth * np.maximum(0.0, 1.0 - turnover * cost_per_side)
    factor[0] = 1.0
    return np.cumprod(factor)


def verificar_paridad(close: pd.DataFrame, W: pd.DataFrame,
                      tol: float = 1e-9) -> float:
    """Devuelve la diferencia relativa maxima contra `lab.simular`. Debe ser ~0."""
    lenta, _ = lab.simular(close, W)
    rapida = simular_rapido(close.pct_change().fillna(0.0).values, W.values)
    dif = float(np.abs(rapida / lenta.values - 1.0).max())
    if dif > tol:
        raise AssertionError(f"El motor rapido NO reproduce lab.simular: "
                             f"diferencia relativa maxima {dif:.2e}")
    return dif
