"""
Tests del resumen diario (`src/loops/daily_summary.py`).

Es el mensaje de Telegram que el dueño recibe cada medianoche UTC, y durante
mucho tiempo fue **la única forma de saber cómo iba el bot sin abrir la base**.
Un resumen que miente es peor que no tener resumen: en mayo de 2026 se descubrió
que descontaba las comisiones DOS veces y hacía aparecer como perdedores trades
que habían ganado.

Ese bug es el que fijan estos tests. La convención está documentada en el propio
módulo y es sutil:

    tabla `trades` del bot vivo  ->  pnl_usd YA es neto de fees
    backtest                     ->  pnl_usd es BRUTO

Son convenciones distintas para el mismo nombre de columna, y confundirlas fue
exactamente el error. Es la misma familia de los seis bugs del proyecto: una
suposición sobre qué significa un dato, que nadie verificó.
"""

from __future__ import annotations

from unittest.mock import AsyncMock, MagicMock, patch

import pytest

from src.loops.daily_summary import build_daily_summary


def _cfg():
    return {"paper_trading": {"enabled": True}}


def _portfolio(equity=1000.0, peak=1000.0):
    p = MagicMock()
    p.get_equity = AsyncMock(return_value=equity)
    p.peak_equity = peak
    return p


def _executor(abiertas=0):
    ex = MagicMock()
    ex.get_open_trades = AsyncMock(return_value=[{"id": i} for i in range(abiertas)])
    return ex


def _stats(trades=0, wins=0, pnl=0.0, profit=0.0, loss=0.0):
    return {"trades_today": trades, "wins_today": wins, "daily_pnl": pnl,
            "gross_profit": profit, "gross_loss": loss}


async def _construir(stats, portfolio=None, executor=None):
    with patch("src.loops.daily_summary.db") as db:
        # `fetch_required` (no `fetch_one`): la query es una agregación y el
        # módulo usa el helper que garantiza fila.
        db.fetch_required = AsyncMock(return_value=stats)
        return await build_daily_summary(portfolio or _portfolio(),
                                         executor or _executor(), _cfg())


# ------------------------------------------------------------- un día sin nada

@pytest.mark.asyncio
async def test_dia_sin_trades_no_divide_por_cero():
    """Con la señal apagada puede pasar días sin operar. No puede explotar."""
    r = await _construir(_stats())
    assert r["trades_today"] == 0
    assert r["win_rate"] == 0
    assert r["profit_factor"] is None, "sin pérdidas no hay PF que reportar"


@pytest.mark.asyncio
async def test_dia_solo_con_ganadoras_no_inventa_profit_factor():
    """
    Sin pérdidas el PF sería infinito. Se reporta None, no un número enorme.

    El bug inverso —devolver 0 cuando gross_loss era 0— ya apareció en la
    auditoría matemática del 28/05/2026.
    """
    r = await _construir(_stats(trades=3, wins=3, pnl=30.0, profit=30.0, loss=0.0))
    assert r["profit_factor"] is None
    assert r["win_rate"] == 100.0


# ------------------------------------------------------- números del día -----

@pytest.mark.asyncio
async def test_win_rate_y_profit_factor_con_dia_mixto():
    r = await _construir(_stats(trades=10, wins=4, pnl=5.0, profit=20.0, loss=15.0))
    assert r["win_rate"] == 40.0
    assert r["profit_factor"] == pytest.approx(1.33, abs=0.01)


@pytest.mark.asyncio
async def test_el_pnl_del_dia_se_reporta_tal_cual_viene_de_la_DB():
    """
    NO se le restan fees: en la tabla `trades` del bot vivo, `pnl_usd` ya es neto.

    Éste es el test que impide que vuelva el bug del doble descuento. Si alguien
    "arregla" el módulo restando fees_usd otra vez —como pasó el 29/05 asumiendo
    la convención del backtest—, este test falla.
    """
    r = await _construir(_stats(trades=2, wins=1, pnl=7.53, profit=10.0, loss=2.47))
    assert r["daily_pnl"] == pytest.approx(7.53)


@pytest.mark.asyncio
async def test_un_dia_perdedor_reporta_pnl_negativo():
    r = await _construir(_stats(trades=5, wins=1, pnl=-12.4, profit=3.0, loss=15.4))
    assert r["daily_pnl"] < 0
    assert r["profit_factor"] < 1.0, "un PF bajo 1 es un día perdedor"


# ------------------------------------------------------------- drawdown -----

@pytest.mark.asyncio
async def test_drawdown_se_mide_contra_el_pico_historico():
    """No contra el balance inicial: el drawdown es desde el máximo alcanzado."""
    r = await _construir(_stats(), portfolio=_portfolio(equity=900.0, peak=1200.0))
    assert r["drawdown_pct"] == pytest.approx(25.0)


@pytest.mark.asyncio
async def test_en_maximo_historico_el_drawdown_es_cero():
    r = await _construir(_stats(), portfolio=_portfolio(equity=1500.0, peak=1500.0))
    assert r["drawdown_pct"] == pytest.approx(0.0)


@pytest.mark.asyncio
async def test_pico_en_cero_no_divide_por_cero():
    """Bot recién arrancado, antes del primer snapshot."""
    r = await _construir(_stats(), portfolio=_portfolio(equity=0.0, peak=0.0))
    assert r["drawdown_pct"] == 0


# --------------------------------------------------------- posiciones -------

@pytest.mark.asyncio
async def test_cuenta_las_posiciones_abiertas():
    r = await _construir(_stats(), executor=_executor(abiertas=3))
    assert r["open_positions"] == 3


@pytest.mark.asyncio
async def test_el_resumen_trae_todas_las_claves_que_telegram_espera():
    """
    Si falta una clave, el mensaje de Telegram revienta con KeyError a
    medianoche y el dueño se queda sin su único reporte del día.
    """
    r = await _construir(_stats(trades=1, wins=1, pnl=1.0, profit=1.0, loss=0.5))
    for k in ("equity", "daily_pnl", "trades_today", "wins_today", "win_rate",
              "profit_factor", "open_positions", "drawdown_pct"):
        assert k in r, f"falta la clave {k}"
