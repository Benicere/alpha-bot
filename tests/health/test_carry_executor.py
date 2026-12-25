"""
Tests del adapter de ejecución del carry (src/carry/live.py) con DB mockeada.

Foco en lo que tiene riesgo real:
- cobro de funding sobre el notional correcto y acumulación,
- mapeo perp→spot,
- que el costo de rotación derivado del config coincida con el core (el
  candado anti-divergencia paper/backtest).
"""

import sys
from pathlib import Path
from unittest.mock import AsyncMock, patch

sys.path.insert(0, str(Path(__file__).resolve().parent.parent.parent))

import pytest

from src.carry import core
from src.carry.live import CarryExecutor, _spot_symbol


def _cfg():
    return {
        "paper_trading": {"enabled": True, "initial_balance": 1000.0},
        "fees": {"taker_pct": 0.05, "maker_pct": 0.02, "slippage_pct": 0.02,
                 "spot_taker_pct": 0.10},
        "exchange": {},
    }


def test_spot_symbol_mapping():
    assert _spot_symbol("BTC/USDT:USDT") == "BTC/USDT"
    assert _spot_symbol("ETH/USDT:USDT") == "ETH/USDT"


def test_rotation_cost_config_coincide_con_core():
    # 2*(0.05+0.02) + 2*(0.10+0.02) = 0.14 + 0.24 = 0.38 == core.ROTATION_COST_PCT
    f = _cfg()["fees"]
    expected = 2 * (f["taker_pct"] + f["slippage_pct"]) + 2 * (f["spot_taker_pct"] + f["slippage_pct"])
    assert expected == pytest.approx(core.ROTATION_COST_PCT)


@pytest.mark.asyncio
async def test_collect_funding_acumula_sobre_notional():
    ex = CarryExecutor(_cfg())
    pos = {"id": 1, "symbol": "BTC/USDT:USDT", "notional_usd": 500.0,
           "funding_collected_usd": 0.0, "funding_settlements": 0}

    with patch("src.carry.live.db.execute", new=AsyncMock()) as m_exec:
        pnl = await ex.collect_funding(pos, 0.0001)  # +0.01% sobre 500 = 0.05
        assert pnl == pytest.approx(0.05)
        assert pos["funding_collected_usd"] == pytest.approx(0.05)
        assert pos["funding_settlements"] == 1
        m_exec.assert_awaited()  # persistió

        await ex.collect_funding(pos, -0.0002)  # paga 0.10
        assert pos["funding_collected_usd"] == pytest.approx(0.05 - 0.10)
        assert pos["funding_settlements"] == 2


@pytest.mark.asyncio
async def test_cum_funding_30d_arma_dict_por_simbolo():
    ex = CarryExecutor(_cfg())
    rows = [{"symbol": "BTC/USDT:USDT", "cum": 0.012},
            {"symbol": "ETH/USDT:USDT", "cum": 0.030}]
    with patch("src.carry.live.db.fetch_all", new=AsyncMock(return_value=rows)):
        out = await ex.cum_funding_30d(["BTC/USDT:USDT", "ETH/USDT:USDT"])
    assert out == {"BTC/USDT:USDT": 0.012, "ETH/USDT:USDT": 0.030}
