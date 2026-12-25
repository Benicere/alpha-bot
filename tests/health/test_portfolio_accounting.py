"""
Tests sobre la sanidad contable del portfolio.

Invariante critico que debe respetarse SIEMPRE:
    cash + sum(stakes_de_posiciones_abiertas) == initial_balance + sum(pnl_cerrados)

Si esta igualdad se rompe, el bot esta perdiendo (o creando) plata "fantasma".
En live trading eso seria un bug grave: significa que el calculo interno divergio
del balance real del exchange.

La logica esta en src/execution/portfolio.py — replicamos la cuenta aqui en una
funcion pura para poder testearla sin DB.
"""

from datetime import datetime, timezone

import pytest


def _stake_of(t: dict) -> float:
    """
    Stake reservado por una posicion abierta.

    Replica la logica de Portfolio.init (fix 08/06/2026): usa stake_usd si esta
    presente (la fuente canonica, guardada en metadata al abrir), y solo cae al
    notional (entry_price * quantity) como fallback para trades viejos. En 1x sin
    leverage los dos coinciden; con leverage divergen y stake_usd es el correcto.
    """
    if "stake_usd" in t:
        return t["stake_usd"]
    return t["entry_price"] * t["quantity"]


def reconstruct_cash(initial_balance: float,
                     closed_trades: list[dict],
                     open_trades: list[dict]) -> float:
    """
    Replica de Portfolio.init: reconstruye el cash actual desde DB.

    Formula:
        cash = initial_balance + sum(closed.pnl_usd) - sum(stake de cada open)
    donde el stake sale de stake_usd (metadata) y solo cae a notional si falta.
    """
    closed_pnl = sum(t["pnl_usd"] for t in closed_trades)
    open_stakes = sum(_stake_of(t) for t in open_trades)
    return initial_balance + closed_pnl - open_stakes


def equity_at(initial_balance: float,
              closed_trades: list[dict],
              open_trades: list[dict],
              current_prices: dict[str, float]) -> float:
    """
    Equity total = cash + valor de mercado de posiciones abiertas.

    Para LONG: valor = quantity * current_price
    Para SHORT: valor = quantity * (2 * entry_price - current_price)  # PnL invertido
    """
    cash = reconstruct_cash(initial_balance, closed_trades, open_trades)

    open_market_value = 0.0
    for t in open_trades:
        cur = current_prices[t["symbol"]]
        if t["side"] == "LONG":
            open_market_value += t["quantity"] * cur
        else:  # SHORT
            open_market_value += t["quantity"] * (2 * t["entry_price"] - cur)
    return cash + open_market_value


def test_cash_inicial_sin_trades_es_initial_balance():
    """Sin trades cerrados ni abiertos, cash == initial_balance. Caso trivial."""
    assert reconstruct_cash(1000.0, [], []) == 1000.0


def test_cash_con_solo_trades_cerrados():
    """Sin posiciones abiertas, cash = initial + sum(pnl). Verificamos suma exacta."""
    closed = [
        {"pnl_usd": 14.6, "fees_usd": 0.5},
        {"pnl_usd": -8.32, "fees_usd": 0.5},
        {"pnl_usd": 7.58, "fees_usd": 0.5},
    ]
    cash = reconstruct_cash(1000.0, closed, [])
    assert cash == 1000.0 + 14.6 - 8.32 + 7.58


def test_cash_descuenta_stakes_de_posiciones_abiertas():
    """Posiciones abiertas reservan cash. Si entry=$100 y qty=5, se reservan $500."""
    open_pos = [
        {"symbol": "BTC", "side": "LONG", "entry_price": 100.0, "quantity": 5.0},
    ]
    cash = reconstruct_cash(1000.0, [], open_pos)
    assert cash == 1000.0 - 500.0


def test_invariante_cash_mas_stakes_es_initial_mas_pnl():
    """El invariante critico. Independiente de cuantos trades haya."""
    closed = [
        {"pnl_usd": 50.0, "fees_usd": 0.0},
        {"pnl_usd": -20.0, "fees_usd": 0.0},
    ]
    open_pos = [
        {"symbol": "X", "side": "LONG", "entry_price": 100.0, "quantity": 3.0},
    ]
    cash = reconstruct_cash(1000.0, closed, open_pos)
    sum_stakes = sum(t["entry_price"] * t["quantity"] for t in open_pos)
    sum_closed_pnl = sum(t["pnl_usd"] for t in closed)
    # Invariante:
    assert cash + sum_stakes == 1000.0 + sum_closed_pnl


def test_equity_long_sube_si_precio_sube():
    """Posicion LONG: si precio sube despues de abrir, equity sube."""
    open_pos = [
        {"symbol": "BTC", "side": "LONG", "entry_price": 100.0, "quantity": 5.0},
    ]
    # Precio sube a 110: ganamos 50 (5 * 10)
    eq = equity_at(1000.0, [], open_pos, current_prices={"BTC": 110.0})
    # cash = 1000 - 500 = 500. open_market_value = 5 * 110 = 550. Total = 1050.
    assert eq == 1050.0


def test_equity_long_baja_si_precio_baja():
    """Posicion LONG: si precio baja, equity baja."""
    open_pos = [{"symbol": "X", "side": "LONG", "entry_price": 100.0, "quantity": 5.0}]
    eq = equity_at(1000.0, [], open_pos, current_prices={"X": 90.0})
    # cash=500, market_value=5*90=450, total=950
    assert eq == 950.0


def test_equity_short_sube_si_precio_baja():
    """Posicion SHORT: ganamos cuando el precio baja."""
    open_pos = [{"symbol": "X", "side": "SHORT", "entry_price": 100.0, "quantity": 5.0}]
    eq = equity_at(1000.0, [], open_pos, current_prices={"X": 90.0})
    # cash = 1000 - 500 = 500
    # SHORT market_value = 5 * (2*100 - 90) = 5 * 110 = 550
    # total = 1050
    assert eq == 1050.0


def test_caso_real_3_trades_cerrados_2_abiertas():
    """Caso real similar al estado del bot: 3 cerrados, 2 abiertas. Verifica el invariante."""
    closed = [
        {"pnl_usd": 14.6, "fees_usd": 0.5},
        {"pnl_usd": 1.25, "fees_usd": 0.5},
        {"pnl_usd": 7.58, "fees_usd": 0.5},
    ]
    open_pos = [
        {"symbol": "BTC", "side": "LONG", "entry_price": 76230.0, "quantity": 0.0067},
        {"symbol": "AAVE", "side": "LONG", "entry_price": 93.10, "quantity": 5.49},
    ]
    cash = reconstruct_cash(1000.0, closed, open_pos)
    sum_stakes = sum(_stake_of(t) for t in open_pos)
    sum_closed_pnl = sum(t["pnl_usd"] for t in closed)
    # Invariante DEBE cumplirse, da igual los valores
    assert abs((cash + sum_stakes) - (1000.0 + sum_closed_pnl)) < 0.01


# --- Fix 08/06/2026: init() usa stake_usd del metadata, NO notional ----------

def test_reconstruct_cash_usa_stake_usd_cuando_existe():
    """
    Hallazgo Fase B: Portfolio.init debe reservar el stake_usd del metadata, no
    el notional (entry_price * quantity). En 1x coinciden; este test fuerza el
    caso donde difieren para garantizar que se usa el stake correcto.
    """
    # Trade donde stake_usd (300) != notional (100*5 = 500). Pasaria solo con
    # leverage, pero el test fija la PROPIEDAD: gana stake_usd.
    open_pos = [
        {"symbol": "X", "side": "LONG", "entry_price": 100.0, "quantity": 5.0,
         "stake_usd": 300.0},
    ]
    cash = reconstruct_cash(1000.0, [], open_pos)
    # Debe reservar 300 (stake real), no 500 (notional)
    assert cash == 1000.0 - 300.0


def test_reconstruct_cash_fallback_a_notional_sin_stake_usd():
    """Trade viejo sin stake_usd en metadata: cae al notional (retrocompat)."""
    open_pos = [
        {"symbol": "X", "side": "LONG", "entry_price": 100.0, "quantity": 5.0},
    ]
    cash = reconstruct_cash(1000.0, [], open_pos)
    # Sin stake_usd, usa notional = 500
    assert cash == 1000.0 - 500.0


def test_stake_usd_y_notional_coinciden_en_1x():
    """
    Sanidad: con sizing 1x (quantity = stake / price), stake_usd == notional.
    Por eso el bug estuvo dormido. Este test documenta por qué.
    """
    stake = 300.0
    price = 100.0
    quantity = stake / price  # 3.0
    notional = price * quantity
    assert notional == stake  # coinciden en 1x
