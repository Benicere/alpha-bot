"""
E2E del bot que está corriendo: ¿decide, ejecuta y anota bien?

Tres cosas que ningún test unitario puede garantizar, porque las tres viven en el
borde entre el código y la base:

1. **La decisión del día llega a la base.** Si el bot decide y no lo registra, el
   tablero miente y el latido semanal informa cualquier cosa. Ya pasó: durante un
   tiempo el 94% de los snapshots tenía tres columnas en NULL y el mensaje de los
   domingos publicaba "COMPRADO en ?".

2. **La contabilidad cierra contra datos reales.** Es el bug que tuvo el carry:
   el equity mostrado (+$3,86) se despegó del real (+$0,03) porque la caja se
   reconstruía mal en cada reinicio. Con 30 reinicios, el número del tablero no
   tenía nada que ver con la plata.

3. **El candado de frescura.** El bot se niega a operar con datos atrasados. Es
   la defensa contra decidir con precios de hace días, y hasta ahora estaba
   probada solo con mocks — o sea, contra una base que decía lo que el test
   quería oír.

Acá la base es real y las velas se escriben de verdad.
"""

from __future__ import annotations

from datetime import UTC, datetime, timedelta

import pytest

pytestmark = [pytest.mark.e2e, pytest.mark.asyncio]

SIMBOLOS = ["BTC/USDT:USDT", "ETH/USDT:USDT"]


async def _sembrar_velas(db, dias: int, subiendo: bool = True,
                         desde_hace_dias: int = 0):
    """
    Escribe `dias` de velas diarias REALES en la base, una por día.

    `subiendo=True` genera una tendencia alcista sostenida: al final el precio
    queda por encima de su media de 200 días y la señal del bot se enciende.
    Con `False` la tendencia es bajante y el bot se queda en efectivo.
    """
    base = datetime.now(UTC) - timedelta(days=desde_hace_dias)
    for s in SIMBOLOS:
        p0 = 50_000.0 if "BTC" in s else 2_000.0
        filas = []
        for i in range(dias):
            ts = base - timedelta(days=dias - i - 1)
            # Rampa suave: sube (o baja) 0,3% por día. Sin ruido a propósito —
            # se está probando la plomería, no la estrategia.
            precio = p0 * ((1.003 if subiendo else 0.997) ** i)
            filas.append((s, ts, "1h", precio, precio * 1.01, precio * 0.99,
                          precio, 1000.0))
        for f in filas:
            await db.execute(
                "INSERT INTO candles (symbol, timestamp, timeframe, open, high,"
                " low, close, volume) VALUES (%s,%s,%s,%s,%s,%s,%s,%s)"
                " ON CONFLICT DO NOTHING", f)


# ============================================ 1. la decisión llega a la base ==

async def test_el_ciclo_decide_y_lo_deja_escrito(tablas_limpias, cfg_e2e):
    """
    El bot mira, decide y **anota**. Si no anota, nadie puede auditarlo después.
    """
    from src.trend.live import TrendExecutor
    from src.trend.loop import trend_cycle
    from src.trend.portfolio import TrendPortfolio

    await _sembrar_velas(tablas_limpias, dias=260, subiendo=True)

    executor = TrendExecutor(cfg_e2e)
    executor._spot = _spot_falso()
    portfolio = TrendPortfolio(initial_balance=1000.0, is_paper=True)
    await portfolio.init()

    decision = await trend_cycle(cfg_e2e, executor, portfolio, None, SIMBOLOS)

    assert decision is not None, "el ciclo se salteó con 260 días de datos frescos"

    fila = await tablas_limpias.fetch_one(
        "SELECT signals, reason, vol_scale FROM trend_signals"
        " ORDER BY timestamp DESC LIMIT 1")
    assert fila is not None, "decidió pero NO lo escribió en trend_signals"
    assert fila["signals"], "la señal quedó vacía"
    assert fila["reason"], "no dejó registrado el motivo de la decisión"


async def test_con_tendencia_alcista_la_senal_se_enciende(tablas_limpias, cfg_e2e):
    """Con precios sobre la media, el bot tiene que querer estar comprado."""
    from src.trend.live import TrendExecutor
    from src.trend.loop import trend_cycle
    from src.trend.portfolio import TrendPortfolio

    await _sembrar_velas(tablas_limpias, dias=260, subiendo=True)

    executor = TrendExecutor(cfg_e2e)
    executor._spot = _spot_falso()
    portfolio = TrendPortfolio(initial_balance=1000.0, is_paper=True)
    await portfolio.init()

    decision = await trend_cycle(cfg_e2e, executor, portfolio, None, SIMBOLOS)
    assert any(decision.signals.values()), (
        f"con tendencia alcista clara la señal debería encenderse: {decision.signals}"
    )


# ================================================= 2. el candado de frescura ==

async def test_con_datos_ATRASADOS_el_bot_NO_opera(tablas_limpias, cfg_e2e):
    """
    El candado, probado contra la base real.

    Es la defensa más importante del bot: decidir con precios de hace una semana
    es peor que no decidir. Acá las velas se escriben con fecha vieja de verdad,
    no se le miente a un mock.
    """
    from src.trend.live import TrendExecutor
    from src.trend.loop import trend_cycle
    from src.trend.portfolio import TrendPortfolio

    # Datos que terminan hace 10 días: más del triple del umbral (3 días).
    await _sembrar_velas(tablas_limpias, dias=260, subiendo=True,
                         desde_hace_dias=10)

    executor = TrendExecutor(cfg_e2e)
    executor._spot = _spot_falso()
    portfolio = TrendPortfolio(initial_balance=1000.0, is_paper=True)
    await portfolio.init()

    decision = await trend_cycle(cfg_e2e, executor, portfolio, None, SIMBOLOS)

    assert decision is None, "OPERÓ CON DATOS DE HACE 10 DÍAS: el candado no anda"

    fila = await tablas_limpias.fetch_one("SELECT count(*) AS n FROM trend_trades")
    assert fila["n"] == 0, "ejecutó órdenes con datos atrasados"


async def test_el_candado_deja_pasar_datos_frescos(tablas_limpias, cfg_e2e):
    """
    La otra mitad: que el candado no sea tan estricto que nunca opere.

    Un freno que frena siempre es tan inútil como uno que no frena nunca.
    """
    from src.trend.live import TrendExecutor

    await _sembrar_velas(tablas_limpias, dias=260, subiendo=True)

    executor = TrendExecutor(cfg_e2e)
    _, fresco = await executor.get_daily_history(SIMBOLOS, 250)
    assert fresco is True, "marcó como atrasados datos que son de hoy"


# ============================================== 3. la contabilidad cierra ====

async def test_la_contabilidad_cierra_contra_la_base_real(tablas_limpias, cfg_e2e):
    """
    Efectivo + tenencias = equity, reconstruido desde `trend_trades`.

    Es el fix de raíz del bug del carry: el portafolio del trend no guarda el
    equity, lo **deriva** de las órdenes. Este test verifica que esa derivación
    funcione leyendo de una base de verdad.
    """
    from src.trend.live import TrendExecutor
    from src.trend.portfolio import TrendPortfolio

    executor = TrendExecutor(cfg_e2e)
    executor._spot = _spot_falso()

    portfolio = TrendPortfolio(initial_balance=1000.0, is_paper=True)
    await portfolio.init()
    assert portfolio.cash == pytest.approx(1000.0), "no arrancó con el capital inicial"

    # Una compra real, escrita en la base por el executor
    precio = 50_000.0
    fill = await executor.execute_order("BTC/USDT:USDT", 500.0, precio,
                                        "test e2e", is_paper=True)
    assert fill is not None, "el executor no registró la orden"

    portfolio.apply_fill("BTC/USDT:USDT", "BUY", 500.0, 500.0 / precio,
                         fill["fee"])

    # La cuenta tiene que cerrar: lo gastado sale del efectivo, menos la comisión
    esperado = 1000.0 - 500.0 - fill["fee"]
    assert portfolio.cash == pytest.approx(esperado, abs=0.01), (
        f"el efectivo no cierra: {portfolio.cash} vs {esperado}"
    )

    equity = portfolio.equity({"BTC/USDT:USDT": precio})
    assert equity == pytest.approx(1000.0 - fill["fee"], abs=0.01), (
        "comprar al mismo precio no puede cambiar el equity salvo por la comisión"
    )


async def test_el_portafolio_se_reconstruye_solo_tras_un_reinicio(tablas_limpias,
                                                                  cfg_e2e):
    """
    EL test que el carry no tuvo.

    Allá, cada reinicio le perdonaba al bot lo que ya había gastado, y con 30
    reinicios el equity mostrado se despegó del real. Acá se simula el reinicio
    creando un portafolio nuevo: tiene que llegar al mismo estado leyendo las
    órdenes de la base, sin memoria de la sesión anterior.
    """
    from src.trend.live import TrendExecutor
    from src.trend.portfolio import TrendPortfolio

    executor = TrendExecutor(cfg_e2e)
    executor._spot = _spot_falso()

    primero = TrendPortfolio(initial_balance=1000.0, is_paper=True)
    await primero.init()
    fill = await executor.execute_order("BTC/USDT:USDT", 500.0, 50_000.0,
                                        "test", is_paper=True)
    primero.apply_fill("BTC/USDT:USDT", "BUY", 500.0, fill["qty"],
                       fill["fee"])

    # --- el bot se reinicia: instancia nueva, cero memoria ---
    segundo = TrendPortfolio(initial_balance=1000.0, is_paper=True)
    await segundo.init()

    assert segundo.cash == pytest.approx(primero.cash, abs=0.01), (
        f"tras reiniciar el efectivo cambió: {primero.cash} -> {segundo.cash}. "
        "Es el bug de contabilidad del carry."
    )
    precios = {"BTC/USDT:USDT": 50_000.0, "ETH/USDT:USDT": 2_000.0}
    assert segundo.equity(precios) == pytest.approx(
        primero.equity(precios), abs=0.01), "el equity no sobrevivió al reinicio"


# ------------------------------------------------------------------ helpers --

def _spot_falso():
    """Binance de mentira. La BASE es real; lo externo se simula."""
    from unittest.mock import AsyncMock, MagicMock

    ex = MagicMock()
    ex.load_markets = AsyncMock(return_value={})
    ex.close = AsyncMock()
    ex.fetch_ticker = AsyncMock(return_value={"last": 50_000.0})
    return ex
