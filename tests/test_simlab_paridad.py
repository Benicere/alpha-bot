"""
Paridad del motor de simulación: las cuatro copias contra la fuente única.

## Por qué este archivo es el más importante de la suite

Seis veces en este proyecto una herramienta midió algo distinto de lo que decía
medir, y ninguna fue un bug escrito — las seis fueron una suposición que nadie
verificó:

  1. el backtest desactivaba el stop loss durante el min_hold; el bot vivo no
  2. el collector guardaba la PREDICCIÓN del funding en vez de la tasa liquidada
  3. el Monte Carlo incluía SHORTs que la estrategia long-only nunca abriría
  4. el carry operó 54 días con 8 pares donde se validó con 36
  5. el test de apalancamiento le pasaba vol targeting, que lo cancelaba
  6. la MA de 200 sobre filas eran 280 días de calendario al mezclar mercados

Los 254 tests del proyecto no detectaron **ninguno**. Todos se encontraron a
mano, mirando un resultado que olía raro. La conclusión no es "tener más
cuidado" —eso se intentó cuatro veces— sino que hacía falta un MECANISMO:

    Toda herramienta que simule algo debe tener un test que la corra contra la
    implementación validada y exija resultados idénticos.

Eso ya existía para el bot de trend (`tools/analysis/trend_replay.py`, 2378/2378
señales idénticas). Este archivo lo extiende al motor de simulación, que es la
otra pieza de la que dependen todos los números del proyecto.

## Qué se verifica

Que `patio_de_recreo/lab.py`, `afuera/lab.py` y los dos motores de agentes
produzcan curvas EXACTAMENTE iguales a `tools/analysis/simlab.py` con los mismos
parámetros — y que el contrato temporal (ningún dato del futuro) se sostenga.
"""

from __future__ import annotations

import sys
from pathlib import Path

import numpy as np
import pandas as pd
import pytest

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT))
sys.path.insert(0, str(ROOT / "patio_de_recreo"))

from tools.analysis import simlab


@pytest.fixture
def datos():
    """Serie determinista con tendencia, ruido y un activo que cae."""
    rng = np.random.default_rng(11)
    n = 800
    fechas = pd.date_range("2016-01-01", periods=n, freq="D")
    px = {f"A{k}": 100 * np.cumprod(1 + rng.normal(d, 0.013, n))
          for k, d in enumerate([0.0005, 0.0001, -0.0003])}
    close = pd.DataFrame(px, index=fechas)
    ma = close.rolling(50).mean()
    sel = (close > ma).astype(float)
    tw = sel.div(sel.sum(axis=1).replace(0, np.nan), axis=0).fillna(0.0)
    return close, tw


# ------------------------------------------------------- las cuatro copias ---

def test_paridad_con_patio_de_recreo(datos):
    """El motor del patio es el que validó la estrategia que corre en el VPS."""
    import lab as patio

    close, tw = datos
    a, sa = simlab.simular(close, tw, trading_days=patio.TRADING_DAYS,
                           costos=patio.COST_PER_SIDE)
    b, sb = patio.simular(close, tw)

    pd.testing.assert_series_equal(a, b)
    assert sa["turnover"] == pytest.approx(sb["turnover"])
    assert sa["n_rebal"] == sb["n_rebal"]


def test_paridad_con_patio_con_vol_target(datos):
    """El vol targeting es donde vive el shift() que evita el look-ahead."""
    import lab as patio

    close, tw = datos
    a, _ = simlab.simular(close, tw, vol_target=0.30, vol_window=30,
                          trading_days=patio.TRADING_DAYS,
                          costos=patio.COST_PER_SIDE)
    b, _ = patio.simular(close, tw, vol_target=0.30, vol_window=30)
    pd.testing.assert_series_equal(a, b)


def test_paridad_con_afuera(datos):
    """`afuera/lab.py` usa 252 días hábiles y costos de ETF."""
    from afuera import lab as af

    close, tw = datos
    a, _ = simlab.simular(close, tw, trading_days=af.TRADING_DAYS,
                          costos=af.COST_PER_SIDE, vol_window=60)
    b, _ = af.simular(close, tw)
    pd.testing.assert_series_equal(a, b)


def test_paridad_con_motor_de_agente_costos_por_activo(datos):
    """El motor de cripto+tradicional cobra un costo distinto por activo."""
    sys.path.insert(0, str(ROOT / "afuera" / "agentes" / "cripto_mas_trad"))
    import motor as mixto

    close, tw = datos
    costos = np.array([0.0003, 0.0007, 0.0005])
    a, _ = simlab.simular(close, tw, trading_days=mixto.TRADING_DAYS, costos=costos)
    b, _ = mixto.simular(close, tw, costos=costos)
    pd.testing.assert_series_equal(a, b)


def test_metricas_identicas_a_las_del_patio(datos):
    import lab as patio

    close, tw = datos
    curva, _ = patio.simular(close, tw)
    ma = simlab.metricas(curva, trading_days=patio.TRADING_DAYS)
    mb = patio.metricas(curva)
    for k in mb:
        assert ma[k] == pytest.approx(mb[k], nan_ok=True), f"difiere en {k}"


# ------------------------------------------------- el contrato temporal ------

def test_sin_look_ahead(datos):
    """
    Cambiar el ÚLTIMO precio no puede alterar el equity de los días anteriores.

    Es la prueba directa de que no se filtra futuro: si el motor usara el retorno
    del mismo día en que fija los pesos, tocar el final movería el pasado.
    """
    close, tw = datos
    a, _ = simlab.simular(close, tw)

    close2 = close.copy()
    close2.iloc[-1] *= 1.4
    b, _ = simlab.simular(close2, tw)

    pd.testing.assert_series_equal(a.iloc[:-1], b.iloc[:-1])


def test_sin_look_ahead_con_vol_target(datos):
    """Idem, con el escalado por volatilidad activo (donde vive el shift)."""
    close, tw = datos
    a, _ = simlab.simular(close, tw, vol_target=0.25)
    close2 = close.copy()
    close2.iloc[-1] *= 1.4
    b, _ = simlab.simular(close2, tw, vol_target=0.25)
    pd.testing.assert_series_equal(a.iloc[:-1], b.iloc[:-1])


# ----------------------------------------------- capacidades que se unieron --

def test_costos_por_activo_cobran_distinto(datos):
    """Un vector de costos tiene que dar distinto que el escalar más barato."""
    close, tw = datos
    barato, _ = simlab.simular(close, tw, costos=0.0003)
    mixto, _ = simlab.simular(close, tw, costos=np.array([0.0003, 0.0030, 0.0030]))
    assert mixto.iloc[-1] < barato.iloc[-1]


def test_borrow_solo_cobra_cuando_hay_posiciones_cortas(datos):
    """
    El préstamo de las patas cortas es alquiler: se paga por día abierto.

    Con pesos solo largos no debe cobrarse nada, o estaríamos castigando
    estrategias que nunca shortean.
    """
    close, tw = datos
    sin_borrow, _ = simlab.simular(close, tw, borrow_annual=0.0)
    con_borrow, _ = simlab.simular(close, tw, borrow_annual=0.05)
    pd.testing.assert_series_equal(sin_borrow, con_borrow)   # tw es long-only

    corto = tw.copy()
    corto["A2"] = -0.3
    a, _ = simlab.simular(close, corto, borrow_annual=0.0)
    b, _ = simlab.simular(close, corto, borrow_annual=0.05)
    assert b.iloc[-1] < a.iloc[-1], "shortear tiene que costar algo"


def test_impacto_de_mercado_penaliza_capital_grande(datos):
    """Mover $100M contra poco volumen tiene que doler más que mover $1.000."""
    close, tw = datos
    vol = pd.DataFrame(5e6, index=close.index, columns=close.columns)
    chico, _ = simlab.simular(close, tw, capital=1_000, usd_vol=vol)
    grande, _ = simlab.simular(close, tw, capital=100_000_000, usd_vol=vol)
    assert grande.iloc[-1] < chico.iloc[-1]


def test_costos_escalan_con_el_multiplicador(datos):
    close, tw = datos
    x1, _ = simlab.simular(close, tw, cost_mult=1.0)
    x3, _ = simlab.simular(close, tw, cost_mult=3.0)
    assert x3.iloc[-1] < x1.iloc[-1]


def test_equity_no_se_va_a_negativo(datos):
    """Una caída total deja el equity en cero, no en números imposibles."""
    close, _ = datos
    catastrofe = close.copy()
    catastrofe.iloc[400:] = catastrofe.iloc[400:] * 0.0001
    tw = pd.DataFrame(1 / 3, index=close.index, columns=close.columns)
    curva, _ = simlab.simular(catastrofe, tw)
    assert (curva >= 0).all()
