"""
La cartera 6 (EXP-06): DeepSeek con internet, cortos y apalancamiento hasta 3x.

Qué protege este archivo:

1. **Que sumar la 6 no tocó la 1, la 2 ni la 5.** Las huellas se tomaron con el
   código del 16/11/2026 ANTES de agregar la 6 (las de la 1 y la 2 son las mismas
   de test_llm_cortos.py). Si este test falla, no se actualiza la huella: se
   revierte el cambio, o se decide a conciencia arrancar ese experimento de nuevo.
2. La cuenta del margen: exposición bruta, deuda, nivel, y cuándo se liquida.
3. Que el interés se cobre por el tiempo que se debió, y se reconstruya igual.
4. Que la baranda no deje pasar de 3x, pero nunca impida achicar una posición.
5. Que una liquidación cierre lo que se puede cerrar y deje el resto para la
   apertura, una sola vez.
"""

from __future__ import annotations

import math
from datetime import UTC, datetime, timedelta
from unittest.mock import AsyncMock

import pytest

from src.llm_trader import consigna, core
from tests.test_llm_cortos import AHORA, HUELLAS_EXP04, _activos, _huella

HUELLA_EXP05 = "9f6969d12e162667891d1a155260bfc91e1b1af53c7c938f59f96ef00abfc42c"
PRECIOS = {"BTC": 100.0, "ETH": 10.0, "SPY": 50.0, "QQQ": 40.0, "GLD": 30.0,
           "TLT": 20.0, "USO": 5.0}
V6 = "deepseek_apalancado"


# ── 1. Lo que ya corre no se tocó ───────────────────────────────────────────

@pytest.mark.parametrize("variante,huella", [*sorted(HUELLAS_EXP04.items()),
                                             ("deepseek_cortos", HUELLA_EXP05)])
def test_la_1_la_2_y_la_5_reciben_exactamente_lo_mismo_que_antes_de_la_6(variante, huella):
    assert _huella(variante) == huella, f"cambió lo que recibe {variante}"


def test_la_6_es_la_5_con_apalancamiento():
    assert V6 in core.VARIANTES and V6 in core.VARIANTES_LLM
    assert V6 in core.CON_INTERNET and V6 in core.CON_CORTOS
    assert core.CON_APALANCAMIENTO == (V6,), "solo la 6 se apalanca"
    assert core.tope_de(V6) == 3.0
    assert all(core.tope_de(v) == 1.0 for v in core.VARIANTES if v != V6)


# ── La consigna ─────────────────────────────────────────────────────────────

def test_la_consigna_de_la_6_dice_los_dos_costos_en_numeros():
    texto = consigna.instrucciones(V6, AHORA, 1000.0)
    assert "entre -3 y 3" in texto
    assert "hasta 3 (300% de tu capital)" in texto
    assert "paga 8% anual" in texto
    assert "por debajo del 25% de lo que tenés expuesto, te liquidan" in texto
    assert "se mueva 11% en contra" in texto and "con 2 veces, 33%" in texto
    assert "esa pérdida no tiene techo" in texto
    assert "Tenés internet" in texto
    assert "No hay apalancamiento" not in texto, "le quedó la regla de la 5"
    nombres = [h["function"]["name"] for h in consigna.herramientas(V6)]
    assert nombres == ["buscar_en_internet", "leer_pagina", "registrar_decision"]
    peso = (consigna.herramientas(V6)[-1]["function"]["parameters"]["properties"]
            ["activos"]["items"]["properties"]["peso_objetivo"])
    assert "entre -3 y 3" in peso["description"]


def test_la_consigna_sigue_a_los_parametros(monkeypatch):
    """Los números no van escritos: si cambia la tasa, cambia lo que lee el modelo."""
    monkeypatch.setattr(core, "TASA_PRESTAMO_ANUAL", 0.05)
    assert "paga 5% anual" in consigna.instrucciones(V6, AHORA, 1000.0)


def _mensaje(margen):
    mercado = {c: {"indicadores": {}, "ultimos": [1.0], "precio": 1.0} for c in core.CLAVES}
    cartera = {"equity": 1000.0, "efectivo": -1000.0, "inicial": 1000.0,
               "pesos": {"BTC": 2.0}, "pendientes": {}}
    return consigna.mensaje_del_dia(AHORA, 3, mercado, cartera, [], False, margen=margen)


def test_el_mensaje_de_la_6_muestra_su_margen():
    m = core.Margen(1000.0, 2000.0, 1000.0)
    texto = _mensaje({"bruta": m.bruta, "deuda": m.deuda, "nivel": m.nivel,
                      "apalancamiento": m.apalancamiento, "intereses": 1.5, "liquidado": None})
    assert "Exposición 2.00 veces tu capital" in texto
    assert "plata prestada $1,000.00 (paga 8% anual)" in texto
    assert "margen 50% (te liquidan por debajo de 25%)" in texto
    assert "LIQUIDARON" not in texto


def test_el_mensaje_avisa_la_liquidacion():
    texto = _mensaje({"bruta": 0.0, "deuda": 0.0, "nivel": math.inf,
                      "apalancamiento": 0.0, "intereses": 4.0,
                      "liquidado": "18/11 a las 03:12 de Nueva York"})
    assert "Sin exposición" in texto
    assert "TE LIQUIDARON el 18/11 a las 03:12" in texto


# ── La validación ───────────────────────────────────────────────────────────

def test_la_6_puede_pasar_de_100_hasta_300():
    d, err = core.validar_decision(_activos({"BTC": 2.0, "SPY": -0.8}), cortos=True, tope=3.0)
    assert err is None and d.pesos["BTC"] == 2.0 and d.pesos["SPY"] == -0.8
    d, err = core.validar_decision(_activos({"BTC": 2.0, "SPY": -1.5}), cortos=True, tope=3.0)
    assert d is None and "el máximo es 300%" in err
    d, err = core.validar_decision(_activos({"BTC": 3.5}), cortos=True, tope=3.0)
    assert d is None and "entre -3 y 3" in err


def test_el_redondeo_se_escala_a_300_sin_dar_vuelta_signos():
    d, err = core.validar_decision(_activos({"BTC": 2.0, "SPY": -1.1}), cortos=True, tope=3.0)
    assert err is None
    assert sum(abs(p) for p in d.pesos.values()) == pytest.approx(3.0)
    assert d.pesos["SPY"] < 0 < d.pesos["BTC"]
    assert "se escalaron a 300%" in d.avisos[0]


def test_con_tope_1_los_mensajes_son_los_de_siempre():
    """Es lo que leen la 1, la 2 y la 5 cuando se equivocan: no puede cambiar."""
    _, err = core.validar_decision(_activos({"SPY": -0.3}))
    assert err == "SPY: peso_objetivo tiene que ser un número entre 0 y 1"
    _, err = core.validar_decision(_activos({"SPY": -1.5}), cortos=True)
    assert err == "SPY: peso_objetivo tiene que ser un número entre -1 y 1"
    _, err = core.validar_decision(_activos({"SPY": 0.6, "GLD": 0.6}))
    assert err == ("los pesos suman 120% y el máximo es 100%: no hay apalancamiento. "
                   "Lo que no asignes queda en efectivo")
    d, _ = core.validar_decision(_activos({"SPY": 0.52, "GLD": 0.51}))
    assert d.avisos == ("los pesos sumaban 103.0%: se escalaron a 100%",)


# ── 2. El margen ────────────────────────────────────────────────────────────

def test_margen_comprado_con_plata_prestada():
    # $1.000 propios, compró $3.000 de BTC: debe $2.000.
    m = core.margen(-2000.0, {"BTC": 30.0}, {"BTC": 100.0})
    assert (m.equity, m.bruta, m.deuda) == (1000.0, 3000.0, 2000.0)
    assert m.apalancamiento == 3.0 and m.nivel == pytest.approx(1 / 3)
    assert not core.hay_que_liquidar(m)


def test_un_corto_ocupa_capital_aunque_el_efectivo_sea_positivo():
    # 100% comprado en SPY y 100% corto en BTC sobre $1.000: la venta en corto
    # paga la compra y el efectivo queda en $1.000, positivo. Pero lo expuesto
    # son $2.000 y se deben $1.000: el efectivo no dice cuánto se debe.
    m = core.margen(1000.0, {"SPY": 20.0, "BTC": -10.0}, {"SPY": 50.0, "BTC": 100.0})
    assert (m.equity, m.bruta, m.deuda) == (1000.0, 2000.0, 1000.0)


def test_sin_apalancamiento_no_hay_deuda():
    m = core.margen(700.0, {"BTC": -3.0}, {"BTC": 100.0})    # corto de 30%
    assert m.deuda == 0.0


def test_cuando_se_liquida():
    assert core.caida_que_liquida(3.0) == pytest.approx(1 / 9)      # 11,1%
    assert core.caida_que_liquida(2.0) == pytest.approx(1 / 3)
    assert core.caida_que_liquida(1.0) == pytest.approx(1.0)
    # 3x comprado en BTC: con una caída de 11% no; con 11,2% sí.
    for caida, liquida in ((0.110, False), (0.112, True)):
        px = 100.0 * (1 - caida)
        m = core.margen(-2000.0, {"BTC": 30.0}, {"BTC": px})
        assert core.hay_que_liquidar(m) is liquida, caida
    assert not core.hay_que_liquidar(core.Margen(500.0, 0.0, 0.0)), "sin exposición no"
    assert core.hay_que_liquidar(core.Margen(-10.0, 100.0, 100.0)), "quebrada sí"


def test_interes():
    assert core.interes(2000.0, core.SEGUNDOS_POR_ANIO) == pytest.approx(160.0)
    assert core.interes(2000.0, 3600) == pytest.approx(160.0 / 8760)
    assert core.interes(0.0, 3600) == 0.0 and core.interes(1000.0, -5) == 0.0


# ── 3 y 4. La contabilidad ──────────────────────────────────────────────────
# `db_falsa` está en tests/conftest.py (la comparten la 5 y la 6).

def _cartera():
    from src.llm_trader.portfolio import CarteraLLM
    return CarteraLLM(V6, 1000.0)


@pytest.mark.asyncio
async def test_comprar_con_plata_prestada_deja_el_efectivo_negativo(db_falsa):
    c = _cartera()
    assert await c.operar("BTC", 2500.0, 100.0, "x", precios=PRECIOS)
    tasa = core.costo_por_lado("BTC")
    assert c.efectivo == pytest.approx(1000 - 2500 - 2500 * tasa)
    assert c.equity(PRECIOS) == pytest.approx(1000 - 2500 * tasa)
    # BTC +10%: el capital sube $250, 25% de lo propio.
    assert c.equity({**PRECIOS, "BTC": 110.0}) == pytest.approx(1250 - 2500 * tasa)


@pytest.mark.asyncio
async def test_la_baranda_no_deja_pasar_de_3x(db_falsa):
    c = _cartera()
    assert await c.operar("BTC", 5000.0, 100.0, "algo llegó mal", precios=PRECIOS)
    assert c.tenencias["BTC"] * 100 == pytest.approx(3000.0), "recortado a 3 x $1.000"
    # Con 3x ya armado, agrandar otra posición no entra.
    assert not await c.operar("SPY", 500.0, 50.0, "más", precios=PRECIOS)


@pytest.mark.asyncio
async def test_achicar_pasa_siempre_aunque_este_pasada_de_3x(db_falsa):
    c = _cartera()
    assert await c.operar("BTC", 3000.0, 100.0, "3x", precios=PRECIOS)
    caida = {**PRECIOS, "BTC": 92.0}          # ahora está expuesta ~3,9x
    assert await c.operar("BTC", -1000.0, 92.0, "achicar", precios=caida)
    assert await c.operar("BTC", -c.tenencias["BTC"] * 92.0, 92.0, "cerrar")
    assert "BTC" not in c.tenencias, "cerrar no necesita ni los precios de los demás"


@pytest.mark.asyncio
async def test_con_el_margen_debajo_del_minimo_no_se_agranda_nada(db_falsa):
    """Un broker no deja abrir posiciones a una cuenta que está para liquidar."""
    c = _cartera()
    await c.operar("BTC", 3000.0, 100.0, "3x", precios=PRECIOS)
    caida = {**PRECIOS, "BTC": 85.0}
    assert core.hay_que_liquidar(c.margen(caida))
    assert not await c.operar("ETH", -50.0, 10.0, "otro corto", precios=caida)
    assert "ETH" not in c.tenencias


@pytest.mark.asyncio
async def test_sin_todos_los_precios_no_se_agranda(db_falsa):
    c = _cartera()
    assert not await c.operar("BTC", 500.0, 100.0, "x", precios={"BTC": 100.0})
    assert c.tenencias == {}


@pytest.mark.asyncio
async def test_un_resto_de_menos_de_10_dolares_se_puede_cerrar(db_falsa):
    """
    Si no, la liquidación no lo cerraba nunca, y se repetía con cada precio:
    miles de Telegram en una noche (lo encontró el code review del 16/11).
    """
    c = _cartera()
    c.tenencias = {"BTC": 0.06}                         # $6 a 100
    assert await c.operar("BTC", -6.0, 100.0, "cerrar el resto")
    assert "BTC" not in c.tenencias
    # Agrandar por menos del mínimo sigue sin valer la comisión.
    assert not await c.operar("ETH", 6.0, 10.0, "chiquita", precios=PRECIOS)


@pytest.mark.asyncio
async def test_el_interes_se_cobra_por_el_tiempo_que_se_debio(db_falsa):
    c = _cartera()
    t0 = datetime(2026, 11, 17, 12, tzinfo=UTC)
    assert await c.cobrar_intereses(PRECIOS, t0) == 0.0, "el primer cobro solo marca el reloj"
    await c.operar("BTC", 3000.0, 100.0, "3x", precios=PRECIOS)
    deuda = c.margen(PRECIOS).deuda
    pagado = await c.cobrar_intereses(PRECIOS, t0 + timedelta(hours=1))
    assert pagado == pytest.approx(deuda * 0.08 / 8760)
    assert c.intereses == pytest.approx(pagado)
    filas = db_falsa.insertadas("llm_intereses")
    assert len(filas) == 2 and filas[1][3] == 3600.0      # (ts, var, deuda, segundos, ...)


@pytest.mark.asyncio
async def test_las_demas_carteras_no_pagan_interes(db_falsa):
    from src.llm_trader.portfolio import CarteraLLM

    c = CarteraLLM("deepseek_cortos", 1000.0)
    assert await c.cobrar_intereses(PRECIOS, datetime.now(UTC)) == 0.0
    assert db_falsa.insertadas("llm_intereses") == []


# ── 5. La liquidación ───────────────────────────────────────────────────────

async def _armada_y_en_caida():
    """2,9x: $2.000 de BTC y $900 de SPY. Después BTC cae 20%."""
    c = _cartera()
    assert await c.operar("BTC", 2000.0, 100.0, "x", precios=PRECIOS)
    assert await c.operar("SPY", 900.0, 50.0, "x", precios=PRECIOS)
    assert c.tenencias["SPY"] * 50.0 == pytest.approx(900.0), "entra entero, sin recorte"
    return c, {**PRECIOS, "BTC": 80.0}


@pytest.mark.asyncio
async def test_liquida_cripto_ya_y_deja_los_etfs_para_la_apertura(db_falsa):
    from src.llm_trader import vigia

    c, precios = await _armada_y_en_caida()
    assert core.hay_que_liquidar(c.margen(precios))
    aviso = AsyncMock()
    ahora = datetime(2026, 11, 18, 8, tzinfo=UTC)          # 03:00 en Nueva York
    assert await vigia.liquidar(c, precios, False, ahora, aviso)
    assert "BTC" not in c.tenencias
    assert c.tenencias["SPY"] > 0, "con la bolsa cerrada, SPY espera la apertura"
    decision = db_falsa.insertadas("llm_decisiones")
    assert len(decision) == 1 and decision[0][3] == "liquidacion", \
        "la liquidación es una decisión más, con su número"
    ventas = [p for p in db_falsa.insertadas("llm_trades") if p[3] == "VENTA"]
    assert len(ventas) == 1 and ventas[0][2] == "BTC" and ventas[0][6] == 80.0
    assert ventas[0][9] == 1, "la orden queda atada a la fila de la liquidación"
    pend = db_falsa.insertadas("llm_pendientes")
    assert len(pend) == 7 and all(p[3] == 0.0 and p[4] == 1 for p in pend)
    texto = aviso.send_message.call_args.args[0]
    assert "LIQUIDADA" in texto and "SPY salen en la próxima apertura" in texto


@pytest.mark.asyncio
async def test_no_liquida_dos_veces_mientras_espera_la_apertura(db_falsa):
    from src.llm_trader import vigia

    c, precios = await _armada_y_en_caida()
    ahora = datetime(2026, 11, 18, 8, tzinfo=UTC)
    assert await vigia.liquidar(c, precios, False, ahora, None)
    antes = len(db_falsa.ejecutadas)
    peor = {**precios, "SPY": 10.0}                         # sigue cayendo, bolsa cerrada
    assert core.hay_que_liquidar(c.margen(peor))
    assert not await vigia.liquidar(c, peor, False, ahora + timedelta(minutes=1), None)
    assert len(db_falsa.ejecutadas) == antes, "ni una consulta: no hay nada que cerrar"


@pytest.mark.asyncio
async def test_con_la_bolsa_abierta_cierra_todo(db_falsa):
    from src.llm_trader import vigia

    c, precios = await _armada_y_en_caida()
    assert await vigia.liquidar(c, precios, True, datetime(2026, 11, 18, 15, tzinfo=UTC), None)
    assert c.tenencias == {}
    m = c.margen(precios)
    assert m.bruta == 0 and m.equity == pytest.approx(c.efectivo)
    cripto, etf = core.costo_por_lado("BTC"), core.costo_por_lado("SPY")
    costos = 2000 * cripto + 900 * etf + 1600 * cripto + 900 * etf
    assert m.equity == pytest.approx(1000 - 400 - costos), "BTC perdió $400; el resto, comisiones"


@pytest.mark.asyncio
async def test_con_margen_sano_no_hace_nada(db_falsa):
    from src.llm_trader import vigia

    c, _ = await _armada_y_en_caida()
    assert not await vigia.liquidar(c, PRECIOS, True, datetime.now(UTC), None)
    assert set(c.tenencias) == {"BTC", "SPY"}


@pytest.mark.asyncio
async def test_una_liquidacion_pendiente_se_ejecuta_aunque_este_quebrada(db_falsa):
    """
    Un salto en la apertura la deja con capital negativo: la orden a cero tiene
    que cerrar igual. Antes el freno de "sin capital no opera" iba primero y la
    marcaba ejecutada sin cerrar nada.
    """
    from src.llm_trader import ejecucion

    c = _cartera()
    c.efectivo, c.tenencias = -2000.0, {"SPY": 50.0}      # 2.500 de SPY a 50
    apertura = 38.0                                         # abre −24%: capital negativo
    assert c.equity({**PRECIOS, "SPY": apertura}) < 0
    p = {"id": 1, "activo": "SPY", "peso_objetivo": 0.0, "decision_id": 7}
    n = await ejecucion._ejecutar_cartera(c, [(p, apertura, datetime.now(UTC))],
                                          PRECIOS, datetime.now(UTC))
    assert n == 1 and "SPY" not in c.tenencias


def test_el_vigia_despierta_en_la_apertura():
    from src.llm_trader import vigia

    lunes = datetime(2026, 11, 23, 9, 30, tzinfo=core.NUEVA_YORK)
    assert vigia.segundos_hasta_apertura(lunes - timedelta(minutes=10)) == 600
    assert vigia.segundos_hasta_apertura(lunes - timedelta(hours=3)) == vigia.ETF_CERRADO_S
    sabado = datetime(2026, 11, 21, 9, 0, tzinfo=core.NUEVA_YORK)
    assert vigia.segundos_hasta_apertura(sabado) == vigia.ETF_CERRADO_S


def test_el_telegram_muestra_la_exposicion_de_la_6():
    from datetime import date

    from src.llm_trader import cerebro as cerebro_mod
    from src.llm_trader import ciclo

    d, _ = core.validar_decision(_activos({"BTC": 2.0, "SPY": -0.4}), cortos=True, tope=3.0)
    res = cerebro_mod.Resultado(estado="ok", decision=d)
    texto = ciclo.mensaje_telegram(date(2026, 11, 17), {V6: res}, {}, {},
                                   None, False, 0.0, None, None, None)
    assert "BTC 200 · SPY -40" in texto and "expuesta 2.40 veces" in texto
    assert "efectivo 0 (%)" in texto
