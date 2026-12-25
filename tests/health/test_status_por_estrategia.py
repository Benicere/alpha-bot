"""
Tests de tools/ops/status.py — que el diagnostico no se rompa al cambiar de estrategia.

El 06/09/2026 se descubrio que `status.py` crasheaba entero con UndefinedTable:
seguia leyendo `circuit_breaker_state`, `trades` y `frozen_pairs`, tablas de la
estrategia de funding que se archivaron al migrar a trend following en agosto.

Es el mismo patron del collector zombie, pero al reves: ahi el bot parecia sano
y estaba roto; aca la herramienta que sirve para DARSE CUENTA de eso estaba
rota. Una herramienta de diagnostico que no arranca se descubre justo cuando se
la necesita — o sea, en el peor momento.

Estos tests fijan las dos propiedades que importan:
  1. La estrategia activa se elige por config (no hardcodeada).
  2. Cada estrategia lee SUS tablas, y una tabla archivada no tumba el comando.

NO conectan a la DB real: mockean `src.db` igual que el resto de la suite.
"""

from unittest.mock import AsyncMock, patch

import pytest

from tools.ops import status as st
from datetime import UTC


# -- Que estrategia corre -----------------------------------------------------

def test_estrategia_activa_es_trend_si_esta_enabled():
    cfg = {"trend": {"enabled": True}, "carry": {"enabled": False}}
    assert st._active_strategy(cfg) == "trend"


def test_estrategia_activa_es_carry_si_solo_carry_esta_enabled():
    cfg = {"trend": {"enabled": False}, "carry": {"enabled": True}}
    assert st._active_strategy(cfg) == "carry"


def test_estrategia_activa_cae_a_funding_si_ninguna_esta_enabled():
    """Sin trend ni carry, el bot original es el que corre (modo recolector)."""
    assert st._active_strategy({}) == "funding"


def test_trend_gana_si_ambas_estan_enabled():
    """
    Config invalida (el selector de src/main.py aborta), pero status es de solo
    lectura: tiene que mostrar ALGO en vez de explotar. Se elige trend porque es
    lo que efectivamente corre hoy.
    """
    cfg = {"trend": {"enabled": True}, "carry": {"enabled": True}}
    assert st._active_strategy(cfg) == "trend"


# -- Cada estrategia mira sus propias tablas ----------------------------------

def test_el_trend_no_vigila_tablas_de_la_estrategia_muerta():
    """
    `signal_rankings` y `funding_rates` son de la estrategia de funding. Si el
    status del trend las vigilara, mostraria una alarma permanente por algo
    esperado — y una alarma siempre encendida entrena a ignorarlas.
    """
    tablas = st._TABLAS_POR_ESTRATEGIA["trend"]
    assert "candles" in tablas, "el trend saca su senal de candles: es critica"
    assert "signal_rankings" not in tablas
    assert "funding_rates" not in tablas


def test_el_carry_si_vigila_funding_rates():
    """El carry vive de cobrar funding: esa tabla es su signo vital."""
    assert "funding_rates" in st._TABLAS_POR_ESTRATEGIA["carry"]


@pytest.mark.asyncio
async def test_freshness_filtra_por_estrategia():
    class _F:
        is_empty = False
        last_insert = __import__("datetime").datetime.now(
            __import__("datetime").timezone.utc)
        age = __import__("datetime").timedelta(minutes=5)
        age_human = "5m"

    todas = {t: _F() for t in
             ["funding_rates", "open_interest", "candles", "signal_rankings"]}
    with patch.object(st, "get_all_table_freshness", AsyncMock(return_value=todas)):
        result = await st._get_data_freshness("trend")

    assert set(result) == {"candles", "open_interest"}


# -- Robustez: una tabla archivada no puede tumbar el comando -----------------

@pytest.mark.asyncio
async def test_funding_state_sobrevive_a_tablas_archivadas():
    """
    Es el bug exacto que se arreglo: con las tablas archivadas, el comando
    entero moria con UndefinedTable. Ahora tiene que devolver el estado que
    pudo juntar y anotar lo que falto.
    """
    import psycopg

    cfg = {"paper_trading": {"enabled": True, "initial_balance": 1000.0}}
    boom = AsyncMock(side_effect=psycopg.errors.UndefinedTable("no existe"))

    with patch.object(st.db, "fetch_one", boom), \
         patch.object(st.db, "fetch_all", boom):
        estado = await st._get_funding_state(cfg)

    assert estado["unavailable"], "deberia anotar que tablas no pudo leer"
    assert estado["initial_balance"] == 1000.0
    assert estado["total_pnl"] == 0.0


@pytest.mark.asyncio
async def test_trend_state_usa_el_equity_del_snapshot_sin_recalcularlo():
    """
    El equity sale de `trend_snapshots`, que ya lo calculo el bot con precios
    reales. Recalcularlo aca con otra formula fue el bug de contabilidad del
    carry (equity mostrado +$3.86 vs real +$0.03). Una sola fuente de verdad.
    """
    from datetime import datetime, timezone
    ahora = datetime.now(UTC)

    snapshot = {
        "timestamp": ahora, "equity": 1078.86, "cash": 246.67,
        "invested_usd": 832.19, "exposure_pct": 77.1, "peak_equity": 1088.90,
        "drawdown_pct": 0.92, "vol_scale": 0.755, "realized_vol": 0.397,
        "signals": "BTC/USDT:USDT,ETH/USDT:USDT",
    }
    decision = {"timestamp": ahora, "signals": "BTC=SI", "vol_scale": 0.755,
                "realized_vol": 0.397, "n_orders": 0, "reason": "comprado"}
    conteo = {"n": 13, "fees": 0.87}

    cfg = {"paper_trading": {"enabled": True, "initial_balance": 1000.0}}
    fetch_one = AsyncMock(side_effect=[snapshot, decision, conteo, {"n": 0}])

    with patch.object(st.db, "fetch_one", fetch_one), \
         patch.object(st.db, "fetch_all", AsyncMock(return_value=[])):
        estado = await st._get_trend_state(cfg)

    assert estado["equity"] == 1078.86, "tiene que venir del snapshot, tal cual"
    assert estado["pnl"] == 78.86
    assert estado["pnl_pct"] == 7.89
    assert estado["holdings"] == "BTC/USDT:USDT,ETH/USDT:USDT"
    assert estado["orders_total"] == 13


@pytest.mark.asyncio
async def test_trend_state_sin_datos_no_explota():
    """Bot recien arrancado: sin snapshots todavia. Devuelve el balance inicial."""
    cfg = {"paper_trading": {"enabled": True, "initial_balance": 1000.0}}
    with patch.object(st.db, "fetch_one", AsyncMock(return_value=None)), \
         patch.object(st.db, "fetch_all", AsyncMock(return_value=[])):
        estado = await st._get_trend_state(cfg)

    assert estado["equity"] == 1000.0
    assert estado["pnl"] == 0.0
    assert estado["last_decision"]["when"] is None


def test_estrategia_activa_es_llm_si_esta_enabled():
    """Desde el 02/11/2026 la que corre es el trader DeepSeek."""
    cfg = {"llm_trader": {"enabled": True}, "trend": {"enabled": False}}
    assert st._active_strategy(cfg) == "llm"
    assert st._TABLAS_POR_ESTRATEGIA["llm"] == ["candles", "open_interest"]
