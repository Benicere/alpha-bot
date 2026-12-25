"""
Mecanicas de factores clasicos sobre ACCIONES INDIVIDUALES, con universo dinamico.

Por que no se reusan las de `afuera/mecanicas.py`: aquellas asumen que todas las
columnas cotizan siempre (seis ETF que arrancan juntos). Aca JPM empieza en 1980
y GS en 1999. Si se rankean columnas con NaN sin cuidado, `rank(axis=1)` las
ignora — bien — pero nada impide que el ranking compare 3 papeles en 1970 contra
100 en 2005 sin declararlo, ni que una accion entre al ranking el dia 2 de su
cotizacion con un "retorno de 12 meses" calculado sobre 2 dias.

Aca la elegibilidad es explicita: para competir en la fila `t` una accion tiene
que tener precio valido hoy Y precio valido `min_hist` ruedas atras. El universo
se declara en cada corrida (cuantos papeles compiten en promedio) porque el
numero de competidores cambia el significado de "los 5 mejores": 5 de 20 es el
25% del universo, 5 de 100 es el 5%.

Todo devuelve pesos objetivo calculados SOLO con informacion hasta la fila `t`;
el motor (`lab.simular`) los aplica al retorno de `t+1`.
"""

from __future__ import annotations

import numpy as np
import pandas as pd


def elegibles(close: pd.DataFrame, min_hist: int = 252) -> pd.DataFrame:
    """Mascara booleana: papeles con precio hoy y con `min_hist` ruedas de vida."""
    return close.notna() & close.shift(min_hist).notna()


def _repartir(sel: pd.DataFrame, ok: pd.DataFrame,
              min_universo: int = 10) -> pd.DataFrame:
    """
    Reparte 1.0 entre las columnas marcadas. Devuelve efectivo si ese dia el
    universo elegible es mas chico que `min_universo`.

    El control es sobre el tamano del UNIVERSO, no sobre cuantas se eligieron.
    La primera version de esta funcion comparaba `min_n` contra la cantidad de
    seleccionadas, y eso ponia en CERO toda config con k < min_n — o sea que
    todas las carteras concentradas (k=3, k=5) corrian vacias y devolvian un
    resultado plano que parecia legitimo. Sexta aparicion del patron del
    proyecto: *la herramienta mide algo distinto de lo que dice medir*. Se
    detecto porque una config long-short devolvio CAGR exactamente 0,00.

    El control sigue haciendo falta: rankear "los 10 mejores" cuando solo hay 12
    papeles vivos (1971) no es un ranking, es tener casi todo el universo.
    """
    n_sel = sel.sum(axis=1)
    universo = ok.sum(axis=1)
    valido = (universo >= min_universo) & (n_sel > 0)
    w = sel.div(n_sel.replace(0, np.nan), axis=0)
    return w.where(valido, 0.0).fillna(0.0)


def _rank_sel(score: pd.DataFrame, ok: pd.DataFrame, k: int,
              mejores: bool) -> pd.DataFrame:
    """Selecciona los k mejores (o peores) de `score`, solo entre elegibles."""
    s = score.where(ok)
    r = s.rank(axis=1, ascending=not mejores)
    return (r <= k) & s.notna()


# ------------------------------------------------------------- momentum ----
def momentum_xs(close: pd.DataFrame, lb: int = 252, k: int = 5, skip: int = 21,
                min_hist: int = 252, absoluto: bool = False,
                min_n: int = 10) -> pd.DataFrame:
    """
    Momentum transversal: los k mejores por retorno de `lb` ruedas, salteando
    las ultimas `skip`.

    `skip=21` con `lb=252` es el famoso "12-1" de Jegadeesh-Titman: se mide el
    retorno de 12 meses pero se ignora el ultimo mes, porque a un mes hay
    REVERSION (lo que subio ultimo tiende a devolverlo) y contaminaria la senial
    de momentum con su propio opuesto.
    """
    p_hoy = close.shift(skip)
    p_ant = close.shift(skip + lb)
    ret = p_hoy / p_ant - 1.0
    ok = elegibles(close, max(min_hist, lb + skip)) & ret.notna()
    sel = _rank_sel(ret, ok, k, mejores=True)
    if absoluto:
        sel &= (ret > 0)
    return _repartir(sel.astype(float), ok, min_n)


def momentum_ls(close: pd.DataFrame, lb: int = 252, k: int = 5, skip: int = 21,
                min_hist: int = 252, min_n: int = 20) -> pd.DataFrame:
    """Long-short: mitad del capital en los k mejores, mitad corta en los k peores."""
    p_hoy = close.shift(skip)
    ret = p_hoy / close.shift(skip + lb) - 1.0
    ok = elegibles(close, max(min_hist, lb + skip)) & ret.notna()
    largos = _repartir(_rank_sel(ret, ok, k, True).astype(float), ok, min_n) * 0.5
    cortos = _repartir(_rank_sel(ret, ok, k, False).astype(float), ok, min_n) * 0.5
    return largos - cortos


# ------------------------------------------------------------ reversion ----
def reversion(close: pd.DataFrame, lb: int = 21, k: int = 5,
              min_hist: int = 252, min_n: int = 10) -> pd.DataFrame:
    """Comprar los k que MAS cayeron en `lb` ruedas (reversion de corto plazo)."""
    ret = close.pct_change(lb)
    ok = elegibles(close, min_hist) & ret.notna()
    return _repartir(_rank_sel(ret, ok, k, mejores=False).astype(float), ok, min_n)


def reversion_ls(close: pd.DataFrame, lb: int = 21, k: int = 5,
                 min_hist: int = 252, min_n: int = 20) -> pd.DataFrame:
    """Long-short de reversion: largo en los que cayeron, corto en los que subieron."""
    ret = close.pct_change(lb)
    ok = elegibles(close, min_hist) & ret.notna()
    largos = _repartir(_rank_sel(ret, ok, k, False).astype(float), ok, min_n) * 0.5
    cortos = _repartir(_rank_sel(ret, ok, k, True).astype(float), ok, min_n) * 0.5
    return largos - cortos


# ---------------------------------------------------------- volatilidad ----
def low_vol(close: pd.DataFrame, ventana: int = 252, k: int = 10,
            min_hist: int = 252, min_n: int = 10) -> pd.DataFrame:
    """Los k papeles menos volatiles. La anomalia mas robusta de la literatura."""
    vol = close.pct_change().rolling(ventana).std()
    ok = elegibles(close, max(min_hist, ventana)) & vol.notna()
    return _repartir(_rank_sel(vol, ok, k, mejores=False).astype(float), ok, min_n)


def high_vol(close: pd.DataFrame, ventana: int = 252, k: int = 10,
             min_hist: int = 252, min_n: int = 10) -> pd.DataFrame:
    """El opuesto. Existe para verificar que low-vol no es un artefacto del motor."""
    vol = close.pct_change().rolling(ventana).std()
    ok = elegibles(close, max(min_hist, ventana)) & vol.notna()
    return _repartir(_rank_sel(vol, ok, k, mejores=True).astype(float), ok, min_n)


def low_beta(close: pd.DataFrame, mercado: pd.Series, ventana: int = 252,
             k: int = 10, min_hist: int = 252, min_n: int = 10) -> pd.DataFrame:
    """Los k de menor beta contra el mercado (version 'betting against beta')."""
    r = close.pct_change()
    rm = mercado.reindex(close.index).pct_change()
    cov = r.rolling(ventana).cov(rm)
    var = rm.rolling(ventana).var()
    beta = cov.div(var, axis=0)
    ok = elegibles(close, max(min_hist, ventana)) & beta.notna()
    return _repartir(_rank_sel(beta, ok, k, mejores=False).astype(float), ok, min_n)


def inv_vol(close: pd.DataFrame, ventana: int = 60,
            min_hist: int = 252) -> pd.DataFrame:
    """Paridad de riesgo sobre todo el universo elegible."""
    vol = close.pct_change().rolling(ventana).std()
    ok = elegibles(close, max(min_hist, ventana)) & (vol > 0)
    inv = (1.0 / vol).where(ok)
    total = inv.sum(axis=1).replace(0, np.nan)
    return inv.div(total, axis=0).fillna(0.0)


# ------------------------------------------------------------ combinado ----
def combo_z(close: pd.DataFrame, factores: dict[str, float], k: int = 10,
            lb_mom: int = 252, skip: int = 21, ventana_vol: int = 252,
            lb_rev: int = 21, min_hist: int = 252,
            min_n: int = 10) -> pd.DataFrame:
    """
    Combina factores por z-score transversal y toma los k del score mas alto.

    Es la forma estandar de la literatura de combinar factores: cada senial se
    estandariza DENTRO de cada fecha (media 0, desvio 1 entre los papeles de ese
    dia), asi ninguna domina por tener otra escala. `factores` es un dict con
    pesos, por ejemplo {"mom": 0.5, "lowvol": 0.5}.
    """
    ok = elegibles(close, max(min_hist, lb_mom + skip, ventana_vol))

    def z(x: pd.DataFrame) -> pd.DataFrame:
        x = x.where(ok)
        return x.sub(x.mean(axis=1), axis=0).div(x.std(axis=1).replace(0, np.nan), axis=0)

    score = pd.DataFrame(0.0, index=close.index, columns=close.columns)
    if factores.get("mom"):
        mom = close.shift(skip) / close.shift(skip + lb_mom) - 1.0
        score = score.add(z(mom) * factores["mom"], fill_value=0.0)
    if factores.get("lowvol"):
        vol = close.pct_change().rolling(ventana_vol).std()
        score = score.add(-z(vol) * factores["lowvol"], fill_value=0.0)
    if factores.get("rev"):
        rev = close.pct_change(lb_rev)
        score = score.add(-z(rev) * factores["rev"], fill_value=0.0)

    score = score.where(ok)
    return _repartir(_rank_sel(score, ok & score.notna(), k, True).astype(float), ok, min_n)


# ------------------------------------------------------------ benchmarks ---
def hold_ew(close: pd.DataFrame, min_hist: int = 252) -> pd.DataFrame:
    """
    Reparto igual entre TODOS los papeles elegibles. La vara real.

    Usa la misma elegibilidad que las estrategias: si una accion no puede ser
    elegida por la estrategia, tampoco entra en la vara. Comparar contra una
    vara con acceso a papeles que la estrategia no tenia seria hacer trampa al
    reves.
    """
    ok = elegibles(close, min_hist)
    return _repartir(ok.astype(float), ok, min_universo=1)


def hold_uno(close: pd.DataFrame, ticker: str) -> pd.DataFrame:
    w = pd.DataFrame(0.0, index=close.index, columns=close.columns)
    if ticker in w.columns:
        w[ticker] = close[ticker].notna().astype(float)
    return w
