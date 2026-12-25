"""Tests de la lógica pura del trader DeepSeek.

Lo que protegen, en orden de cuánto duele si se rompe:
- que una respuesta mal armada del modelo NO se convierta en órdenes (apalancamiento,
  un activo de menos, un número que no es número);
- que el calendario no decida dos veces el mismo día ni antes del cierre;
- que el control al azar sea reproducible y no pueda apalancarse;
- que el costo y el puntaje de las predicciones se calculen como dicen.
"""

from datetime import UTC, date, datetime, timedelta

import pytest

from src.llm_trader import core


def _vista(clave, peso=0.1, prob=0.55):
    return {"activo": clave, "peso_objetivo": peso, "prob_sube_manana": prob,
            "horizonte": "semanas", "tesis": f"tesis de {clave}", "cambiaria_si": "x"}


def _decision(**pesos):
    return {"resumen": "Mercado tranquilo.",
            "activos": [_vista(c, pesos.get(c, 0.1)) for c in core.CLAVES]}


# ── validar_decision ────────────────────────────────────────────────────────

def test_decision_valida():
    d, err = core.validar_decision(_decision())
    assert err is None and d is not None
    assert set(d.pesos) == set(core.CLAVES)
    assert d.pesos["BTC"] == pytest.approx(0.1)
    assert d.vistas["SPY"].prob_sube == pytest.approx(0.55)


def test_falta_un_activo_se_rechaza():
    args = _decision()
    args["activos"] = args["activos"][:-1]
    d, err = core.validar_decision(args)
    assert d is None and "faltan activos" in err


def test_activo_repetido_o_desconocido_se_rechaza():
    args = _decision()
    args["activos"][1]["activo"] = "BTC"
    assert core.validar_decision(args)[0] is None
    args = _decision()
    args["activos"][0]["activo"] = "DOGE"
    d, err = core.validar_decision(args)
    assert d is None and "desconocido" in err


def test_apalancamiento_se_rechaza():
    """Siete activos al 20% = 140%: no se adivina qué quiso decir."""
    d, err = core.validar_decision(_decision(**{c: 0.2 for c in core.CLAVES}))
    assert d is None and "100%" in err


def test_exceso_chico_se_escala_como_redondeo():
    pesos = {c: 0.0 for c in core.CLAVES}
    pesos.update(BTC=0.52, SPY=0.5)                 # 102%: redondeo, no apalancamiento
    d, err = core.validar_decision(_decision(**pesos))
    assert err is None and d is not None
    assert sum(d.pesos.values()) == pytest.approx(1.0)
    assert d.avisos


@pytest.mark.parametrize("malo", [-0.1, 1.5, "mucho", None, True, float("nan")])
def test_peso_invalido_se_rechaza(malo):
    args = _decision()
    args["activos"][0]["peso_objetivo"] = malo
    assert core.validar_decision(args)[0] is None


def test_numero_como_texto_se_acepta():
    args = _decision()
    args["activos"][0]["peso_objetivo"] = "0,25"
    d, _ = core.validar_decision(args)
    assert d is not None and d.pesos["BTC"] == pytest.approx(0.25)


def test_sin_resumen_o_sin_tesis_se_rechaza():
    args = _decision()
    args["resumen"] = "  "
    assert core.validar_decision(args)[0] is None
    args = _decision()
    args["activos"][2]["tesis"] = ""
    assert core.validar_decision(args)[0] is None


def test_lo_que_no_es_un_objeto_se_rechaza():
    for basura in (None, [], "hola", 3):
        assert core.validar_decision(basura)[0] is None


# ── Órdenes ─────────────────────────────────────────────────────────────────

def test_ordenes_mueven_solo_lo_que_supera_el_minimo():
    o = core.ordenes({"BTC": 0.30, "SPY": 0.10}, {"BTC": 0.305, "SPY": 0.30, "GLD": 0.2}, 1000)
    assert "BTC" not in o                       # $5: no vale la comisión
    assert o["SPY"] == pytest.approx(200)
    assert o["GLD"] == pytest.approx(200)


def test_comprar_y_esperar_reparte_todo_en_partes_iguales():
    p = core.pesos_comprar_y_esperar()
    assert sum(p.values()) == pytest.approx(1.0)
    assert len(set(round(v, 9) for v in p.values())) == 1


def test_costos_por_tipo_de_activo():
    assert core.costo_por_lado("BTC") == pytest.approx(0.0012)
    assert core.costo_por_lado("SPY") == pytest.approx(0.0005)


# ── Azar ────────────────────────────────────────────────────────────────────

def test_azar_es_reproducible_y_nunca_apalanca():
    for i in range(50):
        dia = date(2026, 11, 2) + timedelta(days=i)
        a = core.pesos_azar(core.rng_del_dia(dia))
        b = core.pesos_azar(core.rng_del_dia(dia))
        assert a == b
        assert 0 < sum(a.values()) < 1.0
        assert all(v >= 0 for v in a.values())


def test_prob_cambio_azar_sigue_a_la_cartera_1():
    assert core.prob_cambio_azar(0, 0) == pytest.approx(0.5)
    assert core.prob_cambio_azar(2, 98) < 0.05
    assert core.prob_cambio_azar(98, 98) > 0.95


# ── Calendario ──────────────────────────────────────────────────────────────

NY = core.NUEVA_YORK


def _ny(y, m, d, h, mi=0):
    return datetime(y, m, d, h, mi, tzinfo=NY).astimezone(UTC)


def test_dia_de_decision_es_el_de_nueva_york():
    # 03:00 UTC del 03/11 son las 22:00 del 02/11 en Nueva York
    assert core.dia_de_decision(datetime(2026, 11, 3, 3, 0, tzinfo=UTC)) == date(2026, 11, 2)


def test_la_primera_decision_tambien_espera_a_las_1630():
    """
    Hasta el 02/11/2026 el arranque no esperaba: con la clave cargada al mediodía,
    la primera decisión veía los ETFs con la sesión abierta y la segunda llegaba
    29 h después, que el healthcheck leía como una caída.
    """
    assert not core.toca_decidir(_ny(2026, 11, 3, 12), ok_hoy=False, intentos_hoy=0)
    assert core.toca_decidir(_ny(2026, 11, 3, 16, 31), ok_hoy=False, intentos_hoy=0)
    # Si la clave llega a la noche, decide igual ese día: no espera al siguiente.
    assert core.toca_decidir(_ny(2026, 11, 3, 23, 50), ok_hoy=False, intentos_hoy=0)


def test_no_decide_dos_veces_ni_insiste_para_siempre():
    tarde = _ny(2026, 11, 3, 17)
    assert not core.toca_decidir(tarde, ok_hoy=True, intentos_hoy=1)
    assert not core.toca_decidir(tarde, ok_hoy=False, intentos_hoy=core.MAX_INTENTOS_POR_DIA)


def test_horario_de_verano_de_nueva_york():
    """16:30 en NY son 20:30 UTC en julio y 21:30 UTC en noviembre."""
    assert core.toca_decidir(datetime(2026, 7, 1, 20, 31, tzinfo=UTC), False, 0)
    assert not core.toca_decidir(datetime(2026, 11, 4, 20, 31, tzinfo=UTC), False, 0)


def test_faltantes():
    assert core.faltantes({c: 1.0 for c in core.CLAVES}) == []
    assert core.faltantes({c: 1.0 for c in core.CLAVES if c != "TLT"}) == ["TLT"]
    assert core.faltantes({}) == list(core.CLAVES)


def test_la_consigna_dice_el_capital_y_los_costos_verdaderos(monkeypatch):
    """
    Iban escritos a mano ("1.000 dólares", "0,12%"): si cambiaba el capital o un
    fee, el modelo seguía leyendo el número viejo y nada lo detectaba.
    """
    from src.llm_trader import consigna

    ahora = datetime(2026, 11, 3, 21, 31, tzinfo=UTC)
    texto = consigna.instrucciones("deepseek_precio", ahora, 1000.0)
    assert "arrancó con 1.000 dólares" in texto
    assert "0,12% por lado en cripto y 0,05% en ETFs" in texto

    monkeypatch.setattr(core, "ETF_COSTO", 0.001)
    texto = consigna.instrucciones("deepseek_precio", ahora, 2500.0)
    assert "arrancó con 2.500 dólares" in texto
    assert "0,12% por lado en cripto y 0,10% en ETFs" in texto


def test_el_telegram_no_muestra_un_capital_con_un_precio_que_falta():
    """Con TLT sin precio, valdría 0 en la cuenta: sería avisar una caída que no existió."""
    from src.llm_trader import ciclo

    class _Cartera:
        inicial = 1000.0

        def equity(self, precios):
            return sum(precios.values())

    carteras = {v: _Cartera() for v in core.VARIANTES}
    dia = date(2026, 11, 3)
    sin_tlt = {c: 150.0 for c in core.CLAVES if c != "TLT"}
    texto = ciclo.mensaje_telegram(dia, {}, carteras, sin_tlt, None, False, 0.0, None, None, None)
    assert "Faltó el precio de TLT" in texto
    assert "%)" not in texto, "mostró un capital calculado con TLT en cero"

    completos = {c: 150.0 for c in core.CLAVES}
    texto = ciclo.mensaje_telegram(dia, {}, carteras, completos, None, False, 0.0, None, None, None)
    assert "%)" in texto and "Faltó" not in texto


def test_hora_pico_de_deepseek():
    assert core.es_hora_pico(datetime(2026, 11, 3, 7, 0, tzinfo=UTC))       # martes 07 UTC
    assert not core.es_hora_pico(datetime(2026, 11, 3, 21, 30, tzinfo=UTC))  # la decisión
    assert not core.es_hora_pico(datetime(2026, 11, 7, 7, 0, tzinfo=UTC))   # sábado


def test_costo_tokens_fuera_de_pico_es_la_mitad():
    precios = {"entrada_cache": 0.006, "entrada": 0.30, "salida": 1.20}
    uso = {"prompt_cache_hit_tokens": 1_000_000, "prompt_cache_miss_tokens": 1_000_000,
           "completion_tokens": 1_000_000}
    assert core.costo_tokens(uso, precios, pico=True) == pytest.approx(1.506)
    assert core.costo_tokens(uso, precios, pico=False) == pytest.approx(0.753)
    # Sin el desglose de caché, todo lo de entrada se cobra como nuevo.
    assert core.costo_tokens({"prompt_tokens": 1_000_000}, precios, True) == pytest.approx(0.30)


# ── Sesiones ────────────────────────────────────────────────────────────────

def _barra(y, m, d, ap=100.0, ci=101.0):
    inicio = datetime(y, m, d, 9, 30, tzinfo=NY).astimezone(UTC)
    return core.Barra(inicio, date(y, m, d), ap, ci)


def test_orden_de_etf_espera_la_apertura_siguiente():
    barras = [_barra(2026, 11, 2), _barra(2026, 11, 3, ap=105.0)]
    decision = _ny(2026, 11, 2, 16, 30)
    b = core.primera_sesion_despues(barras, decision)
    assert b is not None and b.sesion == date(2026, 11, 3) and b.apertura == 105.0
    assert not core.apertura_firme(b, _ny(2026, 11, 3, 9, 35))
    assert core.apertura_firme(b, _ny(2026, 11, 3, 9, 50))


def test_prediccion_de_etf_se_resuelve_con_el_cierre_siguiente_terminado():
    barras = [_barra(2026, 11, 2, ci=100.0), _barra(2026, 11, 3, ci=102.0)]
    ref = date(2026, 11, 2)
    assert core.sesion_siguiente_cerrada(barras, ref, _ny(2026, 11, 3, 12)) is None
    b = core.sesion_siguiente_cerrada(barras, ref, _ny(2026, 11, 3, 16, 20))
    assert b is not None and b.cierre == 102.0


def test_ultimo_cierre_posible_salta_el_fin_de_semana():
    assert core.ultimo_cierre_posible(_ny(2026, 11, 7, 12)) == date(2026, 11, 6)   # sábado
    assert core.ultimo_cierre_posible(_ny(2026, 11, 9, 10)) == date(2026, 11, 6)   # lunes temprano
    assert core.ultimo_cierre_posible(_ny(2026, 11, 9, 16, 20)) == date(2026, 11, 9)


# ── Indicadores y puntaje ───────────────────────────────────────────────────

def test_indicadores_de_una_serie_conocida():
    cierres = [100.0 * 1.001 ** i for i in range(300)]
    i = core.indicadores(cierres)
    assert i["ret_1d"] == pytest.approx(0.001)
    assert i["vs_media_200"] > 0                  # subiendo: arriba de su media
    assert i["caida_max_1a"] == pytest.approx(0.0)
    assert i["pos_rango_1a"] == pytest.approx(1.0)
    assert i["vol_anual"] == pytest.approx(0.0, abs=1e-9)


def test_indicadores_con_poca_historia_no_inventan():
    i = core.indicadores([100.0, 101.0, 99.0])
    assert i["vs_media_200"] is None and i["vol_anual"] is None and i["ret_20d"] is None


def test_puntaje_de_brier_y_acierto():
    assert core.puntaje(0.5, True) == (None, pytest.approx(0.25))
    acierto, brier = core.puntaje(0.9, False)
    assert acierto is False and brier == pytest.approx(0.81)
    acierto, brier = core.puntaje(0.7, True)
    assert acierto is True and brier == pytest.approx(0.09)
