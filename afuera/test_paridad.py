"""
¿El motor de `afuera/` es el mismo que el validado, o solo se le parece?

Esta es la pregunta que costó 54 días con el carry, y antes de eso el SL del
min_hold, el funding predicho y los SHORTs fantasma. Cuatro veces el mismo
patrón: una herramienta que asume algo distinto de lo que el sistema validado
hace, sin que nadie escriba un bug.

`afuera/lab.py` copia la lógica de `patio_de_recreo/lab.py` cambiando dos
constantes a parámetros. Copiar es barato; demostrar que la copia es fiel es lo
que hace que los resultados valgan. Estos tests corren AMBOS motores sobre los
mismos datos con los mismos números y exigen resultados idénticos.

Correr:  .venv/Scripts/python.exe -m pytest afuera/test_paridad.py -q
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

from afuera import lab as afuera_lab


def _lab_patio():
    """El motor validado. Se importa tarde porque toca la DB al importarse."""
    import lab as patio_lab
    return patio_lab


@pytest.fixture
def datos_sinteticos():
    """Serie determinista con tendencia y ruido: sirve para comparar motores."""
    rng = np.random.default_rng(7)
    n = 900
    fechas = pd.date_range("2015-01-01", periods=n, freq="D")
    precios = {}
    for k, drift in enumerate([0.0004, 0.0002, -0.0001]):
        r = rng.normal(drift, 0.012, n)
        precios[f"A{k}"] = 100 * np.cumprod(1 + r)
    close = pd.DataFrame(precios, index=fechas)
    # Pesos: media móvil de 50, equal weight entre los que están arriba.
    ma = close.rolling(50).mean()
    señal = (close > ma).astype(float)
    tw = señal.div(señal.sum(axis=1).replace(0, np.nan), axis=0).fillna(0.0)
    return close, tw


def test_simular_identico_sin_vol_target(datos_sinteticos):
    close, tw = datos_sinteticos
    patio = _lab_patio()

    a, sa = afuera_lab.simular(close, tw, cost_per_side=patio.COST_PER_SIDE,
                               trading_days=patio.TRADING_DAYS)
    b, sb = patio.simular(close, tw)

    pd.testing.assert_series_equal(a, b)
    assert sa["turnover"] == pytest.approx(sb["turnover"])
    assert sa["n_rebal"] == sb["n_rebal"]


def test_simular_identico_con_vol_target(datos_sinteticos):
    """El vol targeting es donde vive el shift() que evita el look-ahead."""
    close, tw = datos_sinteticos
    patio = _lab_patio()

    a, _ = afuera_lab.simular(close, tw, vol_target=0.30, vol_window=30,
                              cost_per_side=patio.COST_PER_SIDE,
                              trading_days=patio.TRADING_DAYS)
    b, _ = patio.simular(close, tw, vol_target=0.30, vol_window=30)

    pd.testing.assert_series_equal(a, b)


def test_metricas_identicas(datos_sinteticos):
    close, tw = datos_sinteticos
    patio = _lab_patio()
    curva, _ = patio.simular(close, tw)

    ma = afuera_lab.metricas(curva, trading_days=patio.TRADING_DAYS)
    mb = patio.metricas(curva)

    for k in mb:
        assert ma[k] == pytest.approx(mb[k], nan_ok=True), f"difiere en {k}"


def test_costos_escalan_con_el_multiplicador(datos_sinteticos):
    """Sanidad: más costo, menos plata. Cubre el criterio 5 del registro."""
    close, tw = datos_sinteticos
    barato, _ = afuera_lab.simular(close, tw, cost_mult=1.0)
    caro, _ = afuera_lab.simular(close, tw, cost_mult=3.0)
    assert caro.iloc[-1] < barato.iloc[-1]


def test_sin_look_ahead_en_la_senal(datos_sinteticos):
    """
    Cambiar el ÚLTIMO precio no puede alterar el equity de días anteriores.

    Es la prueba directa de que no se filtra futuro: si el motor usara el
    retorno del mismo día en que fija los pesos, tocar el final movería el pasado.
    """
    close, tw = datos_sinteticos
    a, _ = afuera_lab.simular(close, tw)

    close2 = close.copy()
    close2.iloc[-1] *= 1.5
    b, _ = afuera_lab.simular(close2, tw)

    pd.testing.assert_series_equal(a.iloc[:-1], b.iloc[:-1])


def test_252_dias_da_menos_vol_que_365(datos_sinteticos):
    """
    La diferencia declarada en el pre-registro, verificada.

    Anualizar con 365 sobre datos de mercado que solo tiene 252 barras por año
    infla la volatilidad ~20% y desinfla el Sharpe en la misma proporción.
    """
    close, tw = datos_sinteticos
    curva, _ = afuera_lab.simular(close, tw)

    m252 = afuera_lab.metricas(curva, trading_days=252)
    m365 = afuera_lab.metricas(curva, trading_days=365)

    assert m252["vol"] < m365["vol"]
    assert m252["sharpe"] < m365["sharpe"]
    assert m365["vol"] / m252["vol"] == pytest.approx(np.sqrt(365 / 252), rel=1e-9)
