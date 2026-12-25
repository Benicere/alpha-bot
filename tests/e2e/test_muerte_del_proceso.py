"""
Qué pasa cuando al bot lo matan a mitad de algo.

## Por qué esto importa más acá que en otro proyecto

Al bot lo mataron **30 veces en 54 días** durante el carry, varias por el OOM
killer. No es una hipótesis: es la forma normal en que este proceso termina.

Y el carry pagó el precio: mostraba **+$3,86 de equity cuando el real era
+$0,03**, porque parte del estado vivía solo en memoria y cada reinicio se la
comía. El trend se diseñó para no repetirlo —todo se deriva de `trend_trades`—
pero *diseñado para* no es lo mismo que *verificado que*.

Estos tests matan el proceso en los peores momentos posibles y exigen que al
volver la contabilidad cierre.

## La pregunta que ordena el archivo

No es "¿se rompe?". Es **"¿queda mintiendo?"**. Un bot que reinicia con la
cartera a medio rebalancear está bien: el ciclo siguiente lo completa. Un bot
que reinicia y reporta un número que no es el suyo está mal, aunque parezca
funcionar — y es mucho más difícil de notar.
"""

from __future__ import annotations

import pytest

from src.trend.portfolio import TrendPortfolio

BTC = "BTC/USDT:USDT"
ETH = "ETH/USDT:USDT"


async def _orden(db, symbol, side, usd, qty, price, fee=1.0):
    await db.execute(
        "INSERT INTO trend_trades (timestamp, symbol, side, usd_amount, quantity,"
        " price, fee_usd, reason, is_paper) VALUES (NOW(),%s,%s,%s,%s,%s,%s,'test',true)",
        (symbol, side, usd, qty, price, fee))


async def _snapshot(db, equity, peak):
    await db.execute(
        "INSERT INTO trend_snapshots (timestamp, equity, cash, invested_usd,"
        " exposure_pct, peak_equity, drawdown_pct, is_paper)"
        " VALUES (NOW(),%s,0,0,0,%s,0,true)", (equity, peak))


# ------------------------------------------ lo que YA estaba bien: blindarlo --

@pytest.mark.e2e
@pytest.mark.asyncio
async def test_morir_a_mitad_del_rebalanceo_NO_rompe_la_contabilidad(tablas_limpias):
    """
    F1-B. El bot iba a hacer dos órdenes y lo mataron después de la primera.

    **Esto ya funciona**, y el test existe para que siga funcionando: es el
    resultado directo de derivar todo el estado de `trend_trades`, la decisión
    que el carry no había tomado. Un refactor que "optimice" guardando el
    efectivo en una columna aparte lo rompería, y sin este test nadie se
    enteraría hasta ver un equity raro meses después.

    La cartera queda a medio rebalancear —eso es esperable— pero los números no
    mienten, y el ciclo del día siguiente completa lo que falta.
    """
    db = tablas_limpias
    await _orden(db, BTC, "BUY", 500.0, 0.01, 50000.0, fee=0.5)
    # aquí muere: la segunda orden (vender ETH) nunca se ejecuta

    p = TrendPortfolio(1000.0, is_paper=True)
    await p.init()

    assert p.cash == pytest.approx(499.5), "el efectivo no se reconstruyó bien"
    assert p.holdings == {BTC: pytest.approx(0.01)}
    assert p.equity({BTC: 50000.0}) == pytest.approx(999.5), (
        "la contabilidad no cierra: $1.000 menos $0,50 de comisión")


@pytest.mark.e2e
@pytest.mark.asyncio
async def test_la_contabilidad_sale_de_las_ordenes_y_no_de_los_snapshots(tablas_limpias):
    """
    Un snapshot viejo y equivocado NO puede torcer el efectivo.

    Es exactamente el bug del carry: el estado que se cree en vez de derivarse.
    Acá se escribe a propósito un snapshot que miente y se exige que el
    portfolio lo ignore para el efectivo y las tenencias.
    """
    db = tablas_limpias
    await _orden(db, BTC, "BUY", 500.0, 0.01, 50000.0, fee=0.5)
    await _snapshot(db, equity=99999.0, peak=99999.0)   # snapshot mentiroso

    p = TrendPortfolio(1000.0, is_paper=True)
    await p.init()

    assert p.cash == pytest.approx(499.5), (
        "el efectivo salió del snapshot y no de las órdenes")


# ------------------------------------- lo que estaba mal: F1-C, el pico -------

@pytest.mark.e2e
@pytest.mark.asyncio
async def test_el_pico_sobrevive_aunque_se_pierda_el_snapshot_que_lo_llevaba(
        tablas_limpias):
    """
    F1-C, el arreglo. Medido antes de arreglarlo: el bot llegaba a un pico de
    $2.799, el proceso moría antes de guardarlo, y al reiniciar recordaba
    $2.000. Con BTC cayendo a 40.000 el drawdown real era **35,7%** y el
    reportado **10,1%** — el criterio "caída máxima < 35%" no se disparaba.

    Un freno que no frena es peor que no tener freno, porque uno cree que está.

    El arreglo: el pico se reconstruye también desde el MÁXIMO EQUITY
    registrado. `peak_equity` es un acumulador y se pierde; el `equity` de cada
    fila es un hecho que quedó anotado.
    """
    db = tablas_limpias
    await _orden(db, BTC, "BUY", 1000.0, 0.02, 50000.0, fee=1.0)

    # Un snapshot del pico donde el equity quedó registrado pero el acumulador
    # `peak_equity` se escribió bajo (el pico real ocurrió y se anotó su equity).
    await _snapshot(db, equity=2799.0, peak=2000.0)

    p = TrendPortfolio(2000.0, is_paper=True)
    await p.init()

    assert p.peak_equity == pytest.approx(2799.0), (
        f"el pico se perdió: recuerda ${p.peak_equity:,.2f} en vez de $2.799")

    # Y con el pico correcto, el freno frena.
    equity_caida = p.equity({BTC: 40000.0})
    dd = (p.peak_equity - equity_caida) / p.peak_equity * 100
    assert dd > 35.0, (
        f"drawdown reportado {dd:.1f}%: el criterio de riesgo no se dispararía")


@pytest.mark.e2e
@pytest.mark.asyncio
async def test_el_pico_nunca_baja_aunque_el_equity_caiga(tablas_limpias):
    """
    Un pico que baja no es un pico. Si el máximo pudiera retroceder, el drawdown
    se iría achicando solo a medida que el bot pierde — justo al revés de lo que
    tiene que hacer.
    """
    db = tablas_limpias
    await _orden(db, BTC, "BUY", 1000.0, 0.02, 50000.0, fee=1.0)
    await _snapshot(db, equity=3000.0, peak=3000.0)     # el pico
    await _snapshot(db, equity=1200.0, peak=3000.0)     # ya cayendo

    p = TrendPortfolio(2000.0, is_paper=True)
    await p.init()

    assert p.peak_equity == pytest.approx(3000.0)


@pytest.mark.e2e
@pytest.mark.asyncio
async def test_sin_ningun_snapshot_el_pico_es_el_capital_inicial(tablas_limpias):
    """
    Base recién creada: no hay historia de la cual sacar un pico.

    Tiene que quedar el capital inicial, no cero. Con un pico en cero, la cuenta
    del drawdown divide por cero o da cualquier cosa.
    """
    db = tablas_limpias  # noqa: F841 — la base tiene que estar vacía, y lo está
    p = TrendPortfolio(1000.0, is_paper=True)
    await p.init()

    assert p.peak_equity == pytest.approx(1000.0)


# ------------------------------- morir entre la orden y el snapshot -----------

@pytest.mark.e2e
@pytest.mark.asyncio
async def test_morir_antes_del_snapshot_no_pierde_ni_una_orden(tablas_limpias):
    """
    El bot operó y lo mataron antes de `snapshot()`. No hay ninguna fila en
    `trend_snapshots` de ese momento.

    No se pierde plata: las órdenes ya están escritas y de ahí sale todo. Lo que
    se pierde es el registro del instante, que es cosmético — salvo por el pico,
    que es lo que arregla el test de arriba.
    """
    db = tablas_limpias
    await _orden(db, BTC, "BUY", 400.0, 0.008, 50000.0, fee=0.4)
    await _orden(db, ETH, "BUY", 300.0, 0.1, 3000.0, fee=0.3)
    # muere acá, sin snapshot

    p = TrendPortfolio(1000.0, is_paper=True)
    await p.init()

    assert p.cash == pytest.approx(299.3)
    assert p.holdings[BTC] == pytest.approx(0.008)
    assert p.holdings[ETH] == pytest.approx(0.1)
    assert p.equity({BTC: 50000.0, ETH: 3000.0}) == pytest.approx(999.3)


@pytest.mark.e2e
@pytest.mark.asyncio
async def test_una_venta_completa_deja_la_tenencia_en_CERO_y_no_en_polvo(
        tablas_limpias):
    """
    Comprar y vender la misma cantidad tiene que dejar la tenencia limpia.

    Si quedara un residuo de 1e-15 por redondeo, el bot creería tener una
    posición abierta para siempre y el rebalanceo intentaría venderla en cada
    ciclo, pagando comisiones por nada.
    """
    db = tablas_limpias
    await _orden(db, BTC, "BUY", 500.0, 0.01, 50000.0, fee=0.5)
    await _orden(db, BTC, "SELL", 550.0, 0.01, 55000.0, fee=0.55)

    p = TrendPortfolio(1000.0, is_paper=True)
    await p.init()

    assert BTC not in p.holdings, f"quedó polvo en la tenencia: {p.holdings}"
    assert p.cash == pytest.approx(1048.95)   # 1000 - 500.5 + 550 - 0.55
