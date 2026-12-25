"""
Tests de RiskManager.compute_stake — el position sizing del bot.

Por que existe:
Hasta el 04/06/2026 compute_stake hacia solo cash/free_slots, ignorando el tope
`max_position_pct`. Eso hacia que con 1 slot libre el bot deployara ~100% del
equity en un solo trade — mucho mas agresivo de lo que asumian los stress tests.
El fix aplico el tope: stake = min(cash/slots, equity*max_position_pct).

Estos tests fijan ese contrato para que no se reintroduzca el bug.
"""
import sys
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent.parent.parent))

from src.execution.risk import RiskManager


def _mgr(max_position_pct=0.30, max_open_positions=2):
    cfg = {
        "risk": {
            "max_position_pct": max_position_pct,
            "max_open_positions": max_open_positions,
            "max_daily_drawdown_pct": 8.0,
            "max_total_drawdown_pct": 18.0,
            "circuit_breaker_cooldown_hours": 24,
        },
        "paper_trading": {"enabled": True},
    }
    return RiskManager(cfg)


def test_tope_se_aplica_cuando_el_reparto_excede_el_cap():
    # 1 posicion abierta de 2 -> 1 slot libre -> reparto = todo el cash.
    # Sin tope serian $1000. Con tope 30% de equity $1000 -> $300.
    mgr = _mgr(max_position_pct=0.30)
    stake = mgr.compute_stake(cash=1000.0, open_positions=1, equity=1000.0)
    assert stake == 300.0


def test_reparto_gana_cuando_es_menor_que_el_cap():
    # 0 posiciones abiertas, 2 slots -> reparto = cash/2 = $150.
    # El cap (30% de $1000 = $300) es mayor, asi que gana el reparto.
    mgr = _mgr(max_position_pct=0.30)
    stake = mgr.compute_stake(cash=300.0, open_positions=0, equity=1000.0)
    assert stake == 150.0


def test_sin_slots_libres_devuelve_cero():
    mgr = _mgr(max_open_positions=2)
    assert mgr.compute_stake(cash=1000.0, open_positions=2, equity=1000.0) == 0.0
    assert mgr.compute_stake(cash=1000.0, open_positions=3, equity=1000.0) == 0.0


def test_cap_escala_con_el_equity_no_con_el_cash():
    # El tope es sobre EQUITY (cash + posiciones), no sobre cash. Con equity
    # mas grande que el cash (porque hay valor en posiciones abiertas), el cap
    # es mayor. Aca: cash 200, equity 1000, 1 slot -> reparto 200 < cap 300.
    mgr = _mgr(max_position_pct=0.30)
    stake = mgr.compute_stake(cash=200.0, open_positions=1, equity=1000.0)
    assert stake == 200.0


def test_cap_30pct_es_menos_agresivo_que_50pct():
    # Regresion del cambio 04/06/2026: bajar de 0.50 a 0.30 reduce el stake.
    mgr30 = _mgr(max_position_pct=0.30)
    mgr50 = _mgr(max_position_pct=0.50)
    # 1 slot libre, cash grande -> el cap manda en ambos casos
    s30 = mgr30.compute_stake(cash=5000.0, open_positions=1, equity=1000.0)
    s50 = mgr50.compute_stake(cash=5000.0, open_positions=1, equity=1000.0)
    assert s30 == 300.0
    assert s50 == 500.0
    assert s30 < s50
