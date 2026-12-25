"""Tests de la lógica pura de trend following.

Validan propiedades invariantes, no números mágicos: que la señal sea la
comparación contra la media, que el vol targeting NUNCA apalanque, que sin
historia suficiente el bot se quede afuera en vez de inventar, y que el
cableado temporal no mire el día que opera.
"""

import math

import pytest

from src.trend import core


# ----------------------------------------------------------- media móvil ---
def test_media_movil_sin_historia_devuelve_none():
    assert core.moving_average([1.0] * 10, window=200) is None


def test_media_movil_es_el_promedio_de_la_ventana():
    precios = list(range(1, 201))          # 1..200
    assert core.moving_average(precios, 200) == pytest.approx(100.5)


def test_media_movil_solo_usa_la_ventana_no_toda_la_historia():
    precios = [0.0] * 500 + [10.0] * 200
    assert core.moving_average(precios, 200) == pytest.approx(10.0)


# --------------------------------------------------------------- señal -----
def test_senal_arriba_de_la_media_es_uptrend():
    assert core.is_uptrend(list(range(1, 202)), 200) is True


def test_senal_abajo_de_la_media_no_es_uptrend():
    assert core.is_uptrend(list(range(201, 0, -1)), 200) is False


def test_senal_sin_historia_devuelve_none_no_false():
    # Distinguir "no sé" de "no" evita que el bot opere a ciegas al arrancar.
    assert core.is_uptrend([1.0] * 50, 200) is None


# ------------------------------------------------------------ volatilidad --
def test_volatilidad_de_serie_plana_es_cero():
    assert core.realized_volatility([0.0] * 30) == pytest.approx(0.0)


def test_volatilidad_anualiza_con_raiz_de_365():
    rets = [0.01, -0.01] * 15
    esperado = core.realized_volatility(rets)
    muestra = [0.01, -0.01] * 15
    mean = sum(muestra) / len(muestra)
    var = sum((r - mean) ** 2 for r in muestra) / (len(muestra) - 1)
    assert esperado == pytest.approx(math.sqrt(var) * math.sqrt(365))


def test_volatilidad_sin_historia_devuelve_none():
    assert core.realized_volatility([0.01] * 5, window=30) is None


# ------------------------------------------------------- vol targeting -----
def test_vol_scale_reduce_cuando_el_mercado_esta_violento():
    # vol medida = el doble del objetivo -> tomar la mitad de la posición
    assert core.vol_scale(0.60, target=0.30) == pytest.approx(0.5)


def test_vol_scale_NUNCA_apalanca_aunque_el_mercado_este_calmo():
    # Invariante crítico: sin apalancamiento no hay liquidación posible.
    assert core.vol_scale(0.01, target=0.30) == 1.0
    assert core.vol_scale(0.0001, target=0.30) <= core.MAX_LEVERAGE


def test_vol_scale_sin_dato_se_queda_afuera():
    assert core.vol_scale(None) == 0.0
    assert core.vol_scale(0.0) == 0.0


# -------------------------------------------------------------- decide -----
def _serie(n=400, inicio=100.0, paso=1.0):
    return [inicio + paso * i for i in range(n)]


def test_decide_compra_lo_que_esta_en_tendencia():
    hist = {"BTC": _serie(), "ETH": _serie()}
    d = core.decide(hist)
    assert d.signals == {"BTC": True, "ETH": True}
    assert sum(d.target_weights.values()) == pytest.approx(d.vol_scale)


def test_decide_va_a_efectivo_si_nada_esta_en_tendencia():
    hist = {"BTC": _serie(paso=-0.2), "ETH": _serie(paso=-0.2)}
    d = core.decide(hist)
    assert all(w == 0.0 for w in d.target_weights.values())
    assert "efectivo" in d.reason


def test_decide_reparte_solo_entre_los_que_tienen_senal():
    hist = {"BTC": _serie(), "ETH": _serie(paso=-0.2)}
    d = core.decide(hist)
    assert d.target_weights["ETH"] == 0.0
    assert d.target_weights["BTC"] > 0.0


def test_decide_nunca_asigna_mas_del_100_por_ciento():
    # Ni siquiera con precios sintéticos de volatilidad casi nula.
    hist = {"BTC": [100.0 + 0.0001 * i for i in range(400)],
            "ETH": [100.0 + 0.0001 * i for i in range(400)]}
    d = core.decide(hist)
    assert sum(d.target_weights.values()) <= 1.0 + 1e-9


def test_decide_sin_historia_avisa_y_no_opera():
    hist = {"BTC": [100.0] * 50}
    d = core.decide(hist)
    assert d.target_weights["BTC"] == 0.0
    assert any("historia insuficiente" in w for w in d.warnings)


def test_portfolio_returns_no_mira_el_dia_que_opera():
    """El retorno del día i debe calcularse con la señal de i-1.

    Si el cálculo usara la señal del mismo día, una serie construida para que
    la señal 'adivine' cada movimiento daría todos retornos positivos.
    """
    # sierra: sube, baja, sube... con tendencia alcista de fondo
    precios = []
    p = 100.0
    for i in range(400):
        p *= 1.03 if i % 2 == 0 else 0.98
        precios.append(p)
    rets = core.portfolio_returns({"X": precios})
    assert len(rets) > 0
    # con look-ahead serían todos >= 0; sin look-ahead tiene que haber negativos
    assert any(r < 0 for r in rets), "el core estaría mirando el futuro"


# ------------------------------------------------------------- órdenes -----
def test_rebalance_ignora_movimientos_ridiculos():
    ordenes = core.rebalance_orders({"BTC": 0.500}, {"BTC": 0.5005}, 10_000)
    assert ordenes == {}


def test_rebalance_manda_orden_cuando_supera_el_umbral():
    ordenes = core.rebalance_orders({"BTC": 0.30}, {"BTC": 0.50}, 10_000)
    assert ordenes["BTC"] == pytest.approx(2_000.0)


def test_rebalance_vende_con_signo_negativo():
    ordenes = core.rebalance_orders({"BTC": 0.50}, {"BTC": 0.0}, 10_000)
    assert ordenes["BTC"] == pytest.approx(-5_000.0)


def test_rebalance_cubre_simbolos_que_solo_estan_en_uno_de_los_lados():
    ordenes = core.rebalance_orders({"BTC": 0.5}, {"ETH": 0.5}, 1_000)
    assert ordenes["BTC"] == pytest.approx(-500.0)
    assert ordenes["ETH"] == pytest.approx(500.0)
