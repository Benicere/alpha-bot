"""
AFUERA — el arsenal completo. Sin filtro previo de qué "debería" funcionar.

La primera corrida de `afuera/` probó tres mecánicas long-only sobre seis
activos y se autolimitó con el marco de las cuatro fuentes de rendimiento. Ese
marco sirve para DESCARTAR con argumento, no para decidir qué ni mirar — usarlo
como filtro de exploración fue un error de método, no de criterio.

Acá va lo que quedó afuera: reversión, estacionalidad, volatilidad como señal,
long-short, carry de curva, mínima varianza, ensembles, apalancamiento.

Todo devuelve pesos objetivo (fracción del capital por activo) calculados SOLO
con información hasta la fila `t`; el motor los aplica al retorno de `t+1`.
Las que pueden ir cortas devuelven pesos negativos y lo dicen en el nombre.

REGLA: esto es exploración, no validación. Lo que aparezca acá es un candidato,
no un hallazgo. Un candidato se convierte en hallazgo cuando pasa un
pre-registro firmado ANTES de mirarlo — que es como se validó el trend que
corre hoy, y como murió todo lo demás.
"""

from __future__ import annotations

import numpy as np
import pandas as pd


# ---------------------------------------------------------------- helpers ---
def _normalizar(sel: pd.DataFrame) -> pd.DataFrame:
    """Reparte 1.0 entre las columnas marcadas. Sin marcas → todo en efectivo."""
    n = sel.sum(axis=1).replace(0, np.nan)
    return sel.div(n, axis=0).fillna(0.0)


# ------------------------------------------------------- tendencia / momentum
def trend(close: pd.DataFrame, ventana: int = 200) -> pd.DataFrame:
    """Cada activo sobre su media móvil → comprado; abajo → efectivo."""
    return _normalizar((close > close.rolling(ventana).mean()).astype(float))


def momentum_xs(close: pd.DataFrame, lb: int = 126, k: int = 3,
                absoluto: bool = True) -> pd.DataFrame:
    """Los k con mejor retorno de `lb` días. Con `absoluto`, solo si es > 0."""
    ret = close.pct_change(lb)
    rank = ret.rank(axis=1, ascending=False)
    sel = (rank <= k)
    if absoluto:
        sel &= (ret > 0)
    return _normalizar(sel.astype(float))


def momentum_ls(close: pd.DataFrame, lb: int = 126, k: int = 3) -> pd.DataFrame:
    """
    Long-short: compra los k mejores y vende los k peores, mitad y mitad.

    Es la variante que ALT-05 dejó anotada como "la única civilizada" y que
    nunca se probó fuera de cripto. Neutraliza el mercado: gana con la
    DIFERENCIA entre ganadores y perdedores, no con que todo suba.
    """
    ret = close.pct_change(lb)
    r_alto = ret.rank(axis=1, ascending=False)
    r_bajo = ret.rank(axis=1, ascending=True)
    largos = _normalizar((r_alto <= k).astype(float)) * 0.5
    cortos = _normalizar((r_bajo <= k).astype(float)) * 0.5
    return largos - cortos


def breakout(close: pd.DataFrame, ventana: int = 50) -> pd.DataFrame:
    """Donchian: comprado si está en el máximo de las últimas `ventana` ruedas."""
    maximo = close.rolling(ventana).max()
    return _normalizar((close >= maximo * 0.999).astype(float))


def trend_multi(close: pd.DataFrame, ventanas=(50, 100, 200)) -> pd.DataFrame:
    """
    Ensemble de horizontes: el peso es la fracción de medias que dan señal.

    Un activo sobre las tres medias pesa el triple que uno sobre una sola. Suele
    ser más suave que elegir una ventana y rezar por haber elegido bien.
    """
    votos = sum((close > close.rolling(v).mean()).astype(float) for v in ventanas)
    votos = votos / len(ventanas)
    total = votos.sum(axis=1).replace(0, np.nan)
    return votos.div(total, axis=0).fillna(0.0)


# --------------------------------------------------------------- reversión --
def reversion(close: pd.DataFrame, lb: int = 5, k: int = 3) -> pd.DataFrame:
    """
    Comprar los k que MÁS cayeron en `lb` días. Lo contrario del momentum.

    En índices amplios esto históricamente funciona donde el momentum falla: las
    acciones rebotan en el corto plazo y tienden en el largo. Nunca se probó
    fuera de cripto (adentro murió como `revXS`).
    """
    ret = close.pct_change(lb)
    return _normalizar((ret.rank(axis=1, ascending=True) <= k).astype(float))


def reversion_vs_media(close: pd.DataFrame, ventana: int = 200,
                       umbral: float = -0.05) -> pd.DataFrame:
    """
    Comprar lo que esté al menos `umbral` por debajo de su media móvil.

    "Comprar las caídas", pero solo dentro de una tendencia mayor: exige que el
    activo esté por debajo de su media sin haberse desplomado (piso en 3×umbral),
    para no comprar algo en caída libre.
    """
    ma = close.rolling(ventana).mean()
    dist = close / ma - 1.0
    sel = (dist <= umbral) & (dist > umbral * 3)
    return _normalizar(sel.astype(float))


# ------------------------------------------------------ riesgo / varianza ---
def risk_parity(close: pd.DataFrame, ventana: int = 60) -> pd.DataFrame:
    """Peso inversamente proporcional a la volatilidad de cada activo."""
    inv = 1.0 / close.pct_change().rolling(ventana).std().replace(0.0, np.nan)
    total = inv.sum(axis=1).replace(0, np.nan)
    return inv.div(total, axis=0).fillna(0.0)


def min_varianza(close: pd.DataFrame, ventana: int = 120,
                 k: int = 5) -> pd.DataFrame:
    """
    Los k activos menos volátiles, en partes iguales.

    Aproximación pobre a la cartera de mínima varianza (la de verdad necesita
    invertir la matriz de covarianzas, que con pocos datos es inestable y
    produce pesos absurdos). Acá se busca el efecto, no la elegancia.
    """
    vol = close.pct_change().rolling(ventana).std()
    return _normalizar((vol.rank(axis=1, ascending=True) <= k).astype(float))


def paridad_con_trend(close: pd.DataFrame, ventana: int = 60,
                      ventana_trend: int = 200) -> pd.DataFrame:
    """Paridad de riesgo, pero solo entre los que están sobre su media."""
    inv = 1.0 / close.pct_change().rolling(ventana).std().replace(0.0, np.nan)
    inv = inv.where(close > close.rolling(ventana_trend).mean(), 0.0)
    total = inv.sum(axis=1).replace(0, np.nan)
    return inv.div(total, axis=0).fillna(0.0)


# ------------------------------------------------------- señales externas ---
def filtro_volatilidad(close: pd.DataFrame, base: pd.DataFrame,
                       vix: pd.Series, umbral: float = 20.0,
                       invertir: bool = False) -> pd.DataFrame:
    """
    Aplica una estrategia `base` solo cuando el VIX está bajo (o alto).

    La sabiduría popular dice "cuando hay miedo, afuera". Lo contrario —comprar
    cuando el VIX está alto— es la versión de cobrar prima por pánico, que es
    fuente 3. Se prueban las dos y que los datos decidan.
    """
    v = vix.reindex(close.index).ffill()
    activo = (v > umbral) if invertir else (v < umbral)
    return base.mul(activo.astype(float), axis=0)


def estacionalidad_fin_de_mes(close: pd.DataFrame, base: pd.DataFrame,
                              dias: int = 4) -> pd.DataFrame:
    """
    Estar invertido solo alrededor del cambio de mes.

    Es una de las anomalías de calendario más viejas y documentadas (flujos de
    fondos de pensión). Si sobrevive, el capital pasa el 80% del tiempo afuera,
    lo que la hace combinable con cualquier otra cosa.
    """
    idx = close.index
    fin_de_mes = pd.Series(idx, index=idx).groupby([idx.year, idx.month]).transform("max")
    dist = (fin_de_mes - pd.Series(idx, index=idx)).dt.days
    cerca_fin = dist <= dias
    dia_del_mes = pd.Series(idx.day, index=idx)
    cerca_ini = dia_del_mes <= dias
    return base.mul((cerca_fin | cerca_ini).astype(float), axis=0)


def carry_curva(close: pd.DataFrame, largo: str = "TLT", corto: str = "SHY",
                lb: int = 60) -> pd.DataFrame:
    """
    Carry de curva de bonos: estar en el bono largo cuando viene rindiendo más.

    No es predicción: es tomar el lado de la curva que efectivamente está
    pagando. Fuente 1 (servicio: asumir riesgo de duración por el que se paga
    una prima). Nunca se probó en el proyecto.
    """
    w = pd.DataFrame(0.0, index=close.index, columns=close.columns)
    if largo not in close.columns or corto not in close.columns:
        return w
    mejor_largo = close[largo].pct_change(lb) > close[corto].pct_change(lb)
    w[largo] = mejor_largo.astype(float)
    w[corto] = (~mejor_largo).astype(float)
    return w


# ------------------------------------------------------------- ensembles ---
def ensemble(*partes: pd.DataFrame) -> pd.DataFrame:
    """Promedio de varias estrategias. Diversificar de señal, no de activo."""
    return sum(partes) / len(partes)


def apalancar(w: pd.DataFrame, factor: float = 2.0) -> pd.DataFrame:
    """
    Multiplica la exposición.

    El proyecto prohíbe apalancar en cripto —donde existe la liquidación— y con
    razón. En una cartera diversificada de ETFs con caída máxima del 15% la
    aritmética es otra: apalancar 2× una estrategia de Sharpe alto y drawdown
    bajo es literalmente lo que hace un fondo de paridad de riesgo. Se prueba
    para VER, con el riesgo declarado: 2× también duplica la caída.
    """
    return w * factor


# ------------------------------------------------------------- benchmarks ---
def hold(close: pd.DataFrame, activos: list[str] | None = None) -> pd.DataFrame:
    activos = activos or list(close.columns)
    w = pd.DataFrame(0.0, index=close.index, columns=close.columns)
    w[activos] = 1.0 / len(activos)
    return w


def pesos_fijos(close: pd.DataFrame, pesos: dict[str, float]) -> pd.DataFrame:
    w = pd.DataFrame(0.0, index=close.index, columns=close.columns)
    for k, v in pesos.items():
        if k in w.columns:
            w[k] = v
    return w
