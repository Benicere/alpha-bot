"""
Las mecánicas del pre-registro. Cada una devuelve pesos objetivo (fracción del
capital por activo), fila por fecha.

INVARIANTE: los pesos de la fila `t` se calculan SOLO con información hasta `t`,
y el motor los aplica al retorno de `t+1`. Ninguna función de acá puede mirar
adelante — es lo que verifica `test_paridad.test_sin_look_ahead_en_la_senal`.

Ninguna apalanca: los pesos suman como mucho 1.0. Lo que no está asignado queda
en efectivo rindiendo cero, que es conservador (en la realidad rendiría la tasa
corta, hoy ~4%). Se prefiere subestimar.
"""

from __future__ import annotations

import pandas as pd


def hold(close: pd.DataFrame, activos: list[str] | None = None) -> pd.DataFrame:
    """Comprar y esperar, reparto igual. La vara de no hacer nada."""
    activos = activos or list(close.columns)
    w = pd.DataFrame(0.0, index=close.index, columns=close.columns)
    w[activos] = 1.0 / len(activos)
    return w


def sesenta_cuarenta(close: pd.DataFrame, acciones: str = "SPY",
                     bonos: str = "TLT") -> pd.DataFrame:
    """
    La cartera pasiva estándar: 60% acciones, 40% bonos, rebalanceada.

    Es LA vara del criterio 2 del registro. Cualquier estrategia que no le gane
    a esto ajustada por riesgo está muerta, porque esto no necesita bot, ni VPS,
    ni decisiones, ni que nadie mire una pantalla.
    """
    w = pd.DataFrame(0.0, index=close.index, columns=close.columns)
    w[acciones] = 0.60
    w[bonos] = 0.40
    return w


def trend(close: pd.DataFrame, ventana: int = 200) -> pd.DataFrame:
    """
    M1 — Trend absoluto. El core que corre hoy en el VPS, con otro universo.

    Cada activo contra su propia media móvil: arriba → comprado, abajo →
    efectivo. Reparto igual entre los que estén arriba. Si ninguno lo está,
    todo en efectivo.

    Nota sobre el denominador: se divide por la cantidad de activos que dieron
    señal, no por el total del universo. Con 6 activos y 2 en tendencia, cada
    uno pesa 50%, no 16,7%. Es lo que hace `src/trend/core.decide()`.
    """
    ma = close.rolling(ventana).mean()
    señal = (close > ma).astype(float)
    n = señal.sum(axis=1).replace(0, pd.NA)
    return señal.div(n, axis=0).fillna(0.0).infer_objects(copy=False)


def momentum_xs(close: pd.DataFrame, lookback: int = 252, k: int = 3,
                filtro_absoluto: bool = True) -> pd.DataFrame:
    """
    M2 — Momentum transversal (dual momentum).

    Rankea los activos por retorno de los últimos `lookback` días y se queda con
    los `k` mejores. Con `filtro_absoluto`, además exige que el retorno sea
    positivo: si los mejores del grupo igual están perdiendo, se va a efectivo.

    Esa segunda condición es la diferencia entre "el menos malo" y "algo que
    sube", y es lo que separa al dual momentum del momentum a secas.
    """
    ret = close.pct_change(lookback)
    w = pd.DataFrame(0.0, index=close.index, columns=close.columns)

    for fecha in close.index[lookback:]:
        fila = ret.loc[fecha].dropna()
        if filtro_absoluto:
            fila = fila[fila > 0]
        if fila.empty:
            continue
        elegidos = fila.nlargest(min(k, len(fila))).index
        w.loc[fecha, elegidos] = 1.0 / len(elegidos)

    return w


def risk_parity(close: pd.DataFrame, ventana: int = 60,
                con_trend: bool = False, ventana_trend: int = 200) -> pd.DataFrame:
    """
    M3 — Paridad de riesgo. Diversificación pura, sin señal direccional.

    Cada activo pesa en proporción inversa a su volatilidad: el que se mueve
    poco (bonos) pesa más que el que se mueve mucho (acciones), de modo que
    todos aporten riesgo parecido. Un 60/40 clásico dice "60% de mi PLATA en
    acciones" y termina con ~90% de su RIESGO ahí; esto corrige eso.

    Con `con_trend=True` se combina con el filtro de tendencia: se reparte por
    riesgo, pero solo entre los activos que están sobre su media.
    """
    vol = close.pct_change().rolling(ventana).std()
    inv = 1.0 / vol.replace(0.0, pd.NA)

    if con_trend:
        ma = close.rolling(ventana_trend).mean()
        inv = inv.where(close > ma, 0.0)

    total = inv.sum(axis=1).replace(0, pd.NA)
    return inv.div(total, axis=0).fillna(0.0).infer_objects(copy=False)
