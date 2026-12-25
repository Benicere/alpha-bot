"""
Tests sobre src/backtest/metrics.py — calculo de PF, win rate, edge, drawdown.

Estos tests son la red de seguridad para tomar decisiones de pasar a live: si los
numeros que el bot reporta no se calculan correctamente, todas las decisiones que
dependen de esos numeros estan mal.

Datos sinteticos: construyo trades a mano con PnL conocido para que el resultado
esperado sea verificable sin ambiguedad.
"""

from datetime import datetime, timedelta, timezone, UTC

import pandas as pd
import pytest

from src.backtest.metrics import compute_metrics


def _trade(pnl: float, fee: float = 0.5, hours: float = 12) -> dict:
    """Helper para construir un trade sintetico con la estructura que espera el codigo."""
    entry = datetime(2026, 1, 1, 0, 0, tzinfo=UTC)
    exit_ = entry + timedelta(hours=hours)
    return {
        "pnl_usd": pnl,
        "fees_usd": fee,
        "entry_time": entry,
        "exit_time": exit_,
    }


def test_metrics_empty_trades_returns_zeros():
    """Sin trades, todas las metricas son 0/None — no debe romper."""
    result = compute_metrics(pd.DataFrame(), initial_capital=1000.0)
    assert result["total_trades"] == 0
    assert result["profit_factor"] == 0
    assert result["win_rate"] == 0


def test_pf_simple_3_wins_2_losses():
    """PF tipico: 3 ganadoras de +10 (con fee 0.5 = +9.5 neto), 2 perdedoras de -5
    (con fee 0.5 = -5.5 neto). PF = 28.5 / 11 = 2.59."""
    trades = pd.DataFrame([_trade(10), _trade(10), _trade(10), _trade(-5), _trade(-5)])
    m = compute_metrics(trades, initial_capital=1000.0)
    assert m["total_trades"] == 5
    assert m["win_count"] == 3
    assert m["loss_count"] == 2
    assert m["win_rate"] == 60.0
    # gross_profit = 9.5 * 3 = 28.5; gross_loss = 5.5 * 2 = 11.0
    assert m["profit_factor"] == round(28.5 / 11.0, 2)


def test_win_rate_asimetrico_como_la_estrategia_real():
    """Estrategia real: ~37% win rate. Pocas ganadoras grandes, muchas perdedoras
    chicas. Verificamos que con esa forma asimetrica, PF puede ser >1 igual."""
    # 4 ganadoras de +30 (neto +29.5 c/u) y 6 perdedoras de -10 (neto -10.5 c/u)
    trades = pd.DataFrame(
        [_trade(30) for _ in range(4)] + [_trade(-10) for _ in range(6)]
    )
    m = compute_metrics(trades, initial_capital=1000.0)
    assert m["win_count"] == 4
    assert m["loss_count"] == 6
    assert m["win_rate"] == 40.0
    # gross_profit = 29.5 * 4 = 118; gross_loss = 10.5 * 6 = 63
    assert m["profit_factor"] == round(118 / 63, 2)
    assert m["profit_factor"] > 1.0  # rentable a pesar del win rate <50%


def test_edge_per_trade_pct_es_neto_de_fees():
    """El edge promedio se calcula sobre PnL neto, NO bruto. Es decir incluye fees."""
    # 1 trade de +10 con fee 1: edge neto = (10-1)/1000 * 100 = 0.9%
    trades = pd.DataFrame([_trade(10, fee=1.0)])
    m = compute_metrics(trades, initial_capital=1000.0)
    assert m["edge_per_trade_usd"] == 9.0
    assert m["edge_per_trade_pct"] == 0.9


def test_drawdown_se_calcula_sobre_equity_curve():
    """Drawdown maximo: vamos +20, +20, -50, +10. Equity: 1020, 1040, 990, 1000.
    Peak en 1040, valle en 990 → DD = (990-1040)/1040 * 100 = -4.81%."""
    trades = pd.DataFrame([_trade(20), _trade(20), _trade(-50), _trade(10)])
    m = compute_metrics(trades, initial_capital=1000.0)
    # Con fees de 0.5 c/u: 19.5, 19.5, -50.5, 9.5
    # Equity: 1019.5, 1039, 988.5, 998
    # Peak en 1039, valle en 988.5 → DD = (988.5 - 1039) / 1039 * 100
    expected_dd = abs((988.5 - 1039) / 1039 * 100)
    assert abs(m["max_drawdown_pct"] - round(expected_dd, 2)) < 0.01


def test_pf_con_solo_perdedoras_no_explota():
    """Caso extremo: todas perdedoras. PF debe ser 0 (no infinity, no crash)."""
    trades = pd.DataFrame([_trade(-5), _trade(-3), _trade(-7)])
    m = compute_metrics(trades, initial_capital=1000.0)
    assert m["profit_factor"] == 0  # gross_profit = 0
    assert m["win_count"] == 0


def test_pf_con_solo_ganadoras_es_infinito():
    """Caso extremo opuesto: solo ganadoras. PF debe ser infinito (no crash)."""
    trades = pd.DataFrame([_trade(5), _trade(3), _trade(7)])
    m = compute_metrics(trades, initial_capital=1000.0)
    # gross_loss = 0, asi que PF = inf en el codigo. Round(inf, 2) = inf.
    assert m["profit_factor"] == float("inf") or m["profit_factor"] > 1000


def test_total_return_pct_consistente_con_pnl():
    """total_return_pct debe ser exactamente total_net_pnl / initial_capital * 100."""
    trades = pd.DataFrame([_trade(50), _trade(-20)])
    m = compute_metrics(trades, initial_capital=1000.0)
    # net_pnl: 49.5 + (-20.5) = 29.0
    assert m["total_net_pnl"] == 29.0
    assert m["total_return_pct"] == 2.9
