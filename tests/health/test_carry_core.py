"""
Tests de la lógica pura del carry (src/carry/core.py).

Fijan el contrato de la estrategia delta-neutral (EXP-03): elegir el mejor
carry, decidir entrar/rotar/salir/mantener con histéresis de costo de rotación,
y el PnL del funding. Son funciones puras → no necesitan DB ni red.
"""

import sys
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent.parent.parent))

import pytest

from src.carry import core


# -- best_carry_symbol --------------------------------------------------------

def test_best_carry_elige_el_mayor_positivo():
    sym, val = core.best_carry_symbol({"BTC/USDT:USDT": 0.01, "ETH/USDT:USDT": 0.03})
    assert sym == "ETH/USDT:USDT" and val == 0.03


def test_best_carry_ignora_negativos():
    # Todos negativos → no hay carry que cobrar
    sym, val = core.best_carry_symbol({"BTC/USDT:USDT": -0.01, "ETH/USDT:USDT": -0.005})
    assert sym is None and val == 0.0


def test_best_carry_vacio():
    assert core.best_carry_symbol({}) == (None, 0.0)


# -- decide: sin posición -----------------------------------------------------

def test_entra_al_mejor_cuando_no_hay_posicion():
    d = core.decide(None, {"BTC/USDT:USDT": 0.02, "ETH/USDT:USDT": 0.05})
    assert d.action == "enter" and d.target_symbol == "ETH/USDT:USDT"


def test_se_queda_afuera_si_nadie_paga():
    d = core.decide(None, {"BTC/USDT:USDT": -0.01})
    assert d.action == "stay_out" and d.target_symbol is None


# -- decide: con posición -----------------------------------------------------

def test_mantiene_si_el_par_tenido_sigue_siendo_el_mejor():
    d = core.decide("ETH/USDT:USDT", {"ETH/USDT:USDT": 0.05, "BTC/USDT:USDT": 0.02})
    assert d.action == "hold" and d.target_symbol == "ETH/USDT:USDT"


def test_sale_si_el_carry_se_dio_vuelta():
    d = core.decide("ETH/USDT:USDT", {"ETH/USDT:USDT": -0.001, "BTC/USDT:USDT": 0.02})
    assert d.action == "exit" and d.target_symbol is None


def test_sale_si_el_par_tenido_no_tiene_dato():
    d = core.decide("XYZ/USDT:USDT", {"BTC/USDT:USDT": 0.02})
    assert d.action == "exit"


def test_NO_rota_si_la_mejora_no_supera_el_costo():
    # held 0.020, líder 0.021 → mejora 0.001 (0.1%) < costo rotación 0.38%
    d = core.decide("BTC/USDT:USDT",
                    {"BTC/USDT:USDT": 0.020, "ETH/USDT:USDT": 0.021})
    assert d.action == "hold" and d.target_symbol == "BTC/USDT:USDT"


def test_rota_si_la_mejora_supera_el_costo():
    # held 0.010, líder 0.030 → mejora 0.020 (2%) > costo rotación 0.38%
    d = core.decide("BTC/USDT:USDT",
                    {"BTC/USDT:USDT": 0.010, "ETH/USDT:USDT": 0.030})
    assert d.action == "rotate" and d.target_symbol == "ETH/USDT:USDT"


def test_histeresis_exacta_en_el_umbral_de_costo():
    # mejora == costo exacto → NO rota (estrictamente mayor). Evita el baile.
    cost = core.ROTATION_COST_PCT / 100.0
    d = core.decide("BTC/USDT:USDT",
                    {"BTC/USDT:USDT": 0.010, "ETH/USDT:USDT": 0.010 + cost})
    assert d.action == "hold"


# -- funding_pnl y rotation_cost ---------------------------------------------

def test_funding_pnl_cobra_positivo_y_paga_negativo():
    assert core.funding_pnl(1000.0, 0.0001) == pytest.approx(0.1)
    assert core.funding_pnl(1000.0, -0.0001) == pytest.approx(-0.1)


def test_rotation_cost_full_es_doble_de_media():
    full = core.rotation_cost(1000.0, full=True)
    half = core.rotation_cost(1000.0, full=False)
    assert full == pytest.approx(2 * half)
    assert full == pytest.approx(1000.0 * core.ROTATION_COST_PCT / 100.0)
