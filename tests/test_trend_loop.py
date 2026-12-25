"""Tests del ciclo de trend con DB y exchange mockeados.

Cubren el camino que mueve plata: que compre cuando la señal se enciende, que
venda cuando se apaga, que no opere con datos viejos, y que la contabilidad
sobreviva a un reinicio (el bug que tuvo el carry).
"""

from unittest.mock import AsyncMock, patch

import pytest

from src.trend.live import TrendExecutor
from src.trend.loop import run_trend_loop, trend_cycle
from src.trend.portfolio import TrendPortfolio

SYMS = ["BTC/USDT:USDT", "ETH/USDT:USDT"]
CFG = {"paper_trading": {"enabled": True, "initial_balance": 1000.0}}


def _subiendo(n=400, base=100.0):
    return [base * (1.004 ** i) for i in range(n)]


def _bajando(n=400, base=1000.0):
    return [base * (0.997 ** i) for i in range(n)]


class _Executor:
    """Executor falso que registra lo que le piden ejecutar."""

    # Mismo costo que el executor real: si el mock no lo tuviera, el test
    # validaría un mundo que no existe. Se importa en vez de escribirse: el
    # 0,0007 que estaba acá quedó viejo cuando el trend pasó a cobrar spot.
    cost_rate = TrendExecutor.COSTO_POR_LADO

    def __init__(self, hist, precios, fresco=True):
        self._hist, self._precios, self._fresco = hist, precios, fresco
        self.ordenes = []

    async def get_daily_history(self, symbols, days):
        return self._hist, self._fresco

    async def get_prices(self, symbols):
        return self._precios

    async def execute_order(self, symbol, usd, price, reason, is_paper=True):
        self.ordenes.append((symbol, usd))
        side = "BUY" if usd > 0 else "SELL"
        return {"symbol": symbol, "side": side, "usd": abs(usd),
                "qty": abs(usd) / price, "price": price, "fee": abs(usd) * self.cost_rate}


@pytest.fixture
def db_mock():
    with patch("src.trend.loop.db") as loop_db, patch("src.trend.portfolio.db") as pf_db:
        loop_db.execute = AsyncMock()
        pf_db.execute = AsyncMock()
        pf_db.fetch_all = AsyncMock(return_value=[])
        pf_db.fetch_one = AsyncMock(return_value=None)
        yield loop_db, pf_db


@pytest.mark.asyncio
async def test_compra_cuando_la_senal_se_enciende(db_mock):
    hist = {s: _subiendo() for s in SYMS}
    ex = _Executor(hist, {"BTC/USDT:USDT": 100.0, "ETH/USDT:USDT": 50.0})
    pf = TrendPortfolio(1000.0)

    await trend_cycle(CFG, ex, pf, None, SYMS)

    assert ex.ordenes, "con ambos activos en tendencia tenía que comprar"
    assert all(usd > 0 for _, usd in ex.ordenes), "todas deberían ser compras"
    assert pf.cash < 1000.0
    assert sum(pf.holdings.values()) > 0


@pytest.mark.asyncio
async def test_no_opera_con_datos_viejos(db_mock):
    """Decidir con precios de hace días es peor que no decidir."""
    hist = {s: _subiendo() for s in SYMS}
    ex = _Executor(hist, {"BTC/USDT:USDT": 100.0, "ETH/USDT:USDT": 50.0}, fresco=False)
    pf = TrendPortfolio(1000.0)

    await trend_cycle(CFG, ex, pf, None, SYMS)

    assert ex.ordenes == []
    assert pf.cash == 1000.0


@pytest.mark.asyncio
async def test_se_va_a_efectivo_cuando_la_tendencia_se_da_vuelta(db_mock):
    hist = {s: _bajando() for s in SYMS}
    ex = _Executor(hist, {"BTC/USDT:USDT": 100.0, "ETH/USDT:USDT": 50.0})
    pf = TrendPortfolio(1000.0)
    pf.cash = 0.0
    pf.holdings = {"BTC/USDT:USDT": 5.0, "ETH/USDT:USDT": 10.0}   # 500 + 500

    await trend_cycle(CFG, ex, pf, None, SYMS)

    assert ex.ordenes, "tenía que vender"
    assert all(usd < 0 for _, usd in ex.ordenes), "todas deberían ser ventas"


@pytest.mark.asyncio
async def test_nunca_compra_mas_de_lo_que_tiene_en_efectivo(db_mock):
    """Sin apalancamiento: si no hay efectivo, no se compra."""
    hist = {s: _subiendo() for s in SYMS}
    ex = _Executor(hist, {"BTC/USDT:USDT": 100.0, "ETH/USDT:USDT": 50.0})
    pf = TrendPortfolio(1000.0)
    pf.cash = 50.0     # casi sin efectivo

    await trend_cycle(CFG, ex, pf, None, SYMS)

    assert all(usd <= 50.0 for _, usd in ex.ordenes if usd > 0)
    assert pf.cash >= -1e-9, "el efectivo no puede quedar negativo"


@pytest.mark.asyncio
async def test_no_manda_ordenes_ridiculas(db_mock):
    """Si ya está donde tiene que estar, no opera (y no paga fees al pedo)."""
    hist = {s: _subiendo() for s in SYMS}
    precios = {"BTC/USDT:USDT": 100.0, "ETH/USDT:USDT": 50.0}
    ex = _Executor(hist, precios)
    pf = TrendPortfolio(1000.0)

    await trend_cycle(CFG, ex, pf, None, SYMS)
    n_primero = len(ex.ordenes)
    await trend_cycle(CFG, ex, pf, None, SYMS)      # mismo estado, mismo día

    assert len(ex.ordenes) == n_primero, "no debería re-operar sin cambios"


@pytest.mark.asyncio
async def test_la_contabilidad_sobrevive_un_reinicio():
    """El bug del carry: el estado no puede vivir solo en memoria.

    Se simula un reinicio reconstruyendo el portfolio desde trend_trades y se
    verifica que el efectivo y las tenencias quedan igual que antes de caerse.
    """
    trades = [
        {"symbol": "BTC/USDT:USDT", "side": "BUY", "usd_amount": 300.0,
         "quantity": 3.0, "fee_usd": 0.21},
        {"symbol": "ETH/USDT:USDT", "side": "BUY", "usd_amount": 200.0,
         "quantity": 4.0, "fee_usd": 0.14},
        {"symbol": "BTC/USDT:USDT", "side": "SELL", "usd_amount": 150.0,
         "quantity": 1.5, "fee_usd": 0.105},
    ]
    with patch("src.trend.portfolio.db") as pf_db:
        pf_db.fetch_all = AsyncMock(return_value=trades)
        pf_db.fetch_one = AsyncMock(return_value=None)
        pf = TrendPortfolio(1000.0)
        await pf.init()

    # 1000 - 300 - 0.21 - 200 - 0.14 + 150 - 0.105
    assert pf.cash == pytest.approx(649.545)
    assert pf.holdings["BTC/USDT:USDT"] == pytest.approx(1.5)
    assert pf.holdings["ETH/USDT:USDT"] == pytest.approx(4.0)
    # y el equity valuado a mercado
    eq = pf.equity({"BTC/USDT:USDT": 100.0, "ETH/USDT:USDT": 50.0})
    assert eq == pytest.approx(649.545 + 150.0 + 200.0)


@pytest.mark.asyncio
async def test_el_costo_de_entrada_no_se_pierde_al_reiniciar():
    """Regresión directa del bug del carry: los fees pagados quedan descontados."""
    trades = [{"symbol": "BTC/USDT:USDT", "side": "BUY", "usd_amount": 500.0,
               "quantity": 5.0, "fee_usd": 1.90}]
    with patch("src.trend.portfolio.db") as pf_db:
        pf_db.fetch_all = AsyncMock(return_value=trades)
        pf_db.fetch_one = AsyncMock(return_value=None)
        pf = TrendPortfolio(1000.0)
        await pf.init()

    assert pf.cash == pytest.approx(498.10), "el fee de $1.90 tiene que seguir descontado"
    eq = pf.equity({"BTC/USDT:USDT": 100.0})
    assert eq == pytest.approx(998.10), "el equity no puede ignorar lo ya gastado"


# --------------------------------------------------- contratos con el resto --
def test_los_metodos_del_notificador_que_usa_trend_existen():
    """Regresión del deploy del 07/08: trend_main llamaba a notifier.send(),
    que no existe (es send_message). El bot crasheaba al arrancar, después de
    haber pasado todos los tests — porque ninguno miraba esa llamada.

    Chequeo estático: cada `notifier.X(` que aparece en el módulo trend tiene
    que ser un método real de TelegramNotifier.
    """
    import re
    from pathlib import Path

    from src.utils.telegram import TelegramNotifier

    raiz = Path(__file__).resolve().parents[1]
    archivos = [raiz / "src/trend_main.py", raiz / "src/trend/live.py",
                raiz / "src/trend/loop.py", raiz / "src/trend/portfolio.py"]
    faltantes = []
    for f in archivos:
        for m in re.finditer(r"notifier\.(\w+)\(", f.read_text(encoding="utf-8")):
            if not hasattr(TelegramNotifier, m.group(1)):
                faltantes.append(f"{f.name}: notifier.{m.group(1)}()")
    assert not faltantes, f"métodos inexistentes en TelegramNotifier: {faltantes}"


def test_el_modulo_trend_importa_sin_errores():
    """Que `python -m src.trend_main` no explote por un import o un nombre mal
    escrito antes siquiera de conectarse a nada."""
    import importlib

    for mod in ("src.trend.core", "src.trend.live", "src.trend.loop",
                "src.trend.portfolio", "src.trend_main"):
        importlib.import_module(mod)


def test_el_bot_de_trend_no_carga_pandas():
    """El bot vivo corre en un VPS de 961 MB sin swap y venía siendo matado por
    el OOM killer ~1 vez cada 2 días.

    pandas + numpy son 38 MB que la estrategia NO necesita: el core es Python
    puro. Se colaban porque live.py importaba dos constantes de fees desde
    backtest/engine.py, que sí usa pandas. Si alguien vuelve a importar algo
    pesado desde el módulo trend, este test lo frena acá y no en producción.
    """
    import subprocess
    import sys
    from pathlib import Path

    raiz = Path(__file__).resolve().parents[1]
    r = subprocess.run(
        [sys.executable, "-c",
         "import sys; import src.trend_main; "
         "print('pandas' in sys.modules or 'numpy' in sys.modules)"],
        capture_output=True, text=True, cwd=raiz,
    )
    assert r.returncode == 0, f"el import falló: {r.stderr[-500:]}"
    assert r.stdout.strip() == "False", (
        "el bot de trend está cargando pandas/numpy sin necesitarlos")


@pytest.mark.asyncio
async def test_respeta_el_archivo_STOP(db_mock):
    """El archivo STOP es un feature prometido en CLAUDE.md y el README.

    El carry y el bot de funding lo implementan; el trend NO lo hacía (se
    importaba la función y no se llamaba nunca), así que `touch STOP` no hacía
    nada y la documentación mentía sobre el bot que está corriendo.

    Semántica: no rebalancea, pero tampoco liquida — vender es una decisión de
    trading y el STOP es una decisión operativa.
    """
    hist = {s: _subiendo() for s in SYMS}
    ex = _Executor(hist, {"BTC/USDT:USDT": 100.0, "ETH/USDT:USDT": 50.0})
    pf = TrendPortfolio(1000.0)
    pf.cash = 500.0
    pf.holdings = {"BTC/USDT:USDT": 5.0}

    with patch("src.trend.loop.is_graceful_stop_requested", return_value=True):
        await trend_cycle(CFG, ex, pf, None, SYMS)

    assert ex.ordenes == [], "con STOP no debería operar"
    assert pf.holdings == {"BTC/USDT:USDT": 5.0}, "tampoco debería liquidar"


# ------------------------------------------------- el estado que se publica --
@pytest.mark.asyncio
async def test_trend_cycle_devuelve_la_decision(db_mock):
    """Contrato con el loop: sin esto, los snapshots horarios no tienen qué
    arrastrar y vuelve el bug del signo de pregunta."""
    hist = {s: _subiendo() for s in SYMS}
    ex = _Executor(hist, {"BTC/USDT:USDT": 100.0, "ETH/USDT:USDT": 50.0})
    pf = TrendPortfolio(1000.0)

    decision = await trend_cycle(CFG, ex, pf, None, SYMS)

    assert decision is not None
    assert decision.signals, "la decisión tiene que traer las señales por símbolo"


@pytest.mark.asyncio
async def test_trend_cycle_no_devuelve_decision_con_datos_viejos(db_mock):
    """Si no decidió, no hay nada que arrastrar: mejor NULL que una señal vieja
    presentada como actual."""
    hist = {s: _subiendo() for s in SYMS}
    ex = _Executor(hist, {"BTC/USDT:USDT": 100.0}, fresco=False)

    assert await trend_cycle(CFG, ex, TrendPortfolio(1000.0), None, SYMS) is None


@pytest.mark.asyncio
async def test_el_snapshot_horario_arrastra_la_decision_del_dia(db_mock):
    """Regresión: 94% de los snapshots quedaban con signals/vol_scale en NULL.

    El loop decide una vez por día y toma 23 snapshots más "para el gráfico".
    Esos 23 se tomaban sin la decisión, así que todo lo que lee el ÚLTIMO
    snapshot —el latido semanal de Telegram y el panel "¿Dónde está la plata?"
    de Grafana— mostraba `COMPRADO en ?` en vez de `COMPRADO en BTC, ETH`.
    Con 23 de 24 chances de caer en una fila vacía, el mensaje casi nunca salía
    bien.
    """
    import asyncio as _asyncio

    hist = {s: _subiendo() for s in SYMS}
    ex = _Executor(hist, {"BTC/USDT:USDT": 100.0, "ETH/USDT:USDT": 50.0})
    pf = TrendPortfolio(1000.0)
    stop = _asyncio.Event()

    recibidas = []
    real_snapshot = pf.snapshot

    async def espia(precios, decision=None):
        recibidas.append(decision)
        if len(recibidas) >= 2:      # ya vimos la del día y una horaria
            stop.set()
        return await real_snapshot(precios, decision)

    pf.snapshot = espia

    with patch("src.trend.loop.CHECK_INTERVAL", 0.01):
        await _asyncio.wait_for(
            run_trend_loop(CFG, ex, pf, None, stop, SYMS), timeout=10)

    assert len(recibidas) >= 2, "esperaba la decisión del día y un snapshot horario"
    assert all(d is not None for d in recibidas), (
        "algún snapshot se guardó sin la decisión: vuelve el 'COMPRADO en ?'")
    assert recibidas[-1].signals == recibidas[0].signals, (
        "el snapshot horario tiene que arrastrar la MISMA decisión del día")


@pytest.mark.asyncio
async def test_el_executor_real_cobra_el_fee_de_spot():
    """
    El trend opera SPOT. Hasta el 02/11/2026 cobraba el fee de FUTUROS (0,05%
    en vez de 0,10%, más el slippage en los dos casos) y en 87 días de paper
    nadie lo vio: una orden de $1.000 pagaba $0,70 en vez de $1,20.
    """
    from src.fees import SLIPPAGE, SPOT_TAKER_FEE, TAKER_FEE

    ex = TrendExecutor(CFG, notifier=None)
    with patch("src.db.execute", AsyncMock()):
        fill = await ex.execute_order("BTC/USDT:USDT", 1000.0, 50000.0, "prueba")

    assert fill["fee"] == pytest.approx(1000.0 * (SPOT_TAKER_FEE + SLIPPAGE))
    assert fill["fee"] != pytest.approx(1000.0 * (TAKER_FEE + SLIPPAGE)), (
        "volvió a cobrar el fee de futuros")
