"""Tests del latido semanal.

Lo que importa validar no es que el mensaje sea lindo, sino que DETECTE los
problemas: si el bot dejó de decidir o los datos se atrasaron, el resumen tiene
que decirlo. Un latido que siempre dice "todo bien" es peor que no tenerlo.
"""

from datetime import datetime, timedelta, timezone, UTC

from tools.ops.resumen_semanal import armar_mensaje

AHORA = datetime.now(UTC)


def _datos(**over):
    base = {
        "ultimo": {"equity": 1000.0, "cash": 1000.0, "invested_usd": 0.0,
                   "signals": None, "drawdown_pct": 0.0, "timestamp": AHORA},
        "hace_semana": {"equity": 1000.0},
        "decisiones": {"n": 7, "ultima": AHORA},
        "ordenes": [],
        "ultima_vela": AHORA - timedelta(hours=1),
        "inicial": 1000.0,
    }
    base.update(over)
    return base


def test_semana_normal_sin_operar_no_alarma():
    """El caso más frecuente: el bot no hizo nada porque no había que hacer."""
    m = armar_mensaje(_datos())
    assert "EN EFECTIVO" in m
    assert "Salud: decide todos los días" in m
    assert "Revisar" not in m
    assert "Sin operaciones" in m


def test_detecta_que_el_bot_dejo_de_decidir():
    """El collector zombie otra vez: proceso vivo, loop muerto."""
    m = armar_mensaje(_datos(decisiones={"n": 1, "ultima": AHORA}))
    assert "Revisar" in m
    assert "1 decisiones en 7 días" in m


def test_detecta_datos_de_mercado_atrasados():
    m = armar_mensaje(_datos(ultima_vela=AHORA - timedelta(hours=30)))
    assert "Revisar" in m
    assert "atrasados" in m


def test_avisa_si_no_hay_ningun_snapshot():
    """Si la tabla está vacía, el bot no registró nada: no se puede decir 'todo bien'."""
    m = armar_mensaje(_datos(ultimo=None))
    assert "No hay ningún snapshot" in m
    assert "revisar" in m.lower()


def test_muestra_las_ordenes_de_la_semana():
    ordenes = [{"timestamp": AHORA, "symbol": "BTC/USDT:USDT", "side": "BUY",
                "usd_amount": 500.0, "price": 65000.0}]
    m = armar_mensaje(_datos(ordenes=ordenes))
    assert "BUY BTC" in m
    assert "$500.00" in m
    assert "Órdenes: <b>1</b>" in m


def test_reporta_estar_comprado_con_el_activo():
    m = armar_mensaje(_datos(ultimo={
        "equity": 1100.0, "cash": 300.0, "invested_usd": 800.0,
        "signals": "BTC/USDT:USDT", "drawdown_pct": 0.0, "timestamp": AHORA}))
    assert "COMPRADO" in m
    assert "BTC" in m
    assert "/USDT:USDT" not in m, "el símbolo tiene que salir legible"


def test_calcula_bien_el_retorno_de_la_semana_y_el_total():
    m = armar_mensaje(_datos(
        ultimo={"equity": 1100.0, "cash": 1100.0, "invested_usd": 0.0,
                "signals": None, "drawdown_pct": 0.0, "timestamp": AHORA},
        hace_semana={"equity": 1000.0}))
    assert "+10.00% desde el inicio" in m
    assert "+10.00%" in m


def test_muestra_la_caida_desde_el_pico_solo_si_es_relevante():
    sin_dd = armar_mensaje(_datos())
    assert "Caída desde el pico" not in sin_dd
    con_dd = armar_mensaje(_datos(ultimo={
        "equity": 900.0, "cash": 900.0, "invested_usd": 0.0, "signals": None,
        "drawdown_pct": 10.0, "timestamp": AHORA}))
    assert "Caída desde el pico: 10.0%" in con_dd


def test_siempre_explica_que_el_silencio_es_la_alarma():
    """La frase que le da sentido al mensaje: sin ella es solo ruido."""
    for datos in (_datos(), _datos(decisiones={"n": 0, "ultima": None})):
        assert "algo se rompió" in armar_mensaje(datos)


# ── Trader DeepSeek ─────────────────────────────────────────────────────────

from tools.ops.resumen_semanal import armar_mensaje_llm  # noqa: E402


def _datos_llm(**over):
    base = {
        "ahora": {v: {"variante": v, "equity": 1000.0, "tenencias": "BTC 10%"}
                  for v in ("deepseek_internet", "deepseek_precio",
                            "comprar_y_esperar", "azar")},
        "antes": {}, "aciertos": {},
        "decisiones": {"deepseek_internet": {"ok": 7}, "deepseek_precio": {"ok": 7}},
        "inicio": AHORA - timedelta(days=10), "gasto_semana": 0.31,
        "ultima_vela": AHORA - timedelta(hours=1), "inicial": 1000.0,
    }
    base.update(over)
    return base


def test_llm_sin_arrancar_lo_dice_sin_alarmar():
    m = armar_mensaje_llm(_datos_llm(inicio=None, ahora={}, decisiones={}))
    assert "todavía no arrancó" in m
    assert "Revisar" not in m, "esperar la clave no es una falla"
    assert "algo se rompió" in m


def test_llm_semana_normal_muestra_las_cuatro_carteras():
    m = armar_mensaje_llm(_datos_llm())
    for nombre in ("DeepSeek con internet", "solo con precio", "Comprar y esperar", "Al azar"):
        assert nombre in m
    assert "Salud: decide todos los días" in m


def test_llm_detecta_que_deepseek_dejo_de_decidir():
    """El collector zombie otra vez, versión DeepSeek: proceso vivo, sin decisiones."""
    m = armar_mensaje_llm(_datos_llm(decisiones={"deepseek_internet": {"ok": 2},
                                                  "deepseek_precio": {"ok": 7}}))
    assert "Revisar" in m and "solo 2 decisiones" in m


def test_llm_una_cartera_que_arranco_hace_tres_dias_no_es_una_falla():
    """La 5 se sumó el 11/11 con el experimento en marcha: tres decisiones en tres días es todo."""
    inicios = {"deepseek_internet": AHORA - timedelta(days=10),
               "deepseek_precio": AHORA - timedelta(days=10),
               "deepseek_cortos": AHORA - timedelta(days=2, hours=1)}
    decisiones = {"deepseek_internet": {"ok": 7}, "deepseek_precio": {"ok": 7},
                  "deepseek_cortos": {"ok": 3}}
    m = armar_mensaje_llm(_datos_llm(decisiones=decisiones, inicio_por_cartera=inicios))
    assert "Revisar" not in m
    decisiones["deepseek_cortos"] = {"ok": 0}
    m = armar_mensaje_llm(_datos_llm(decisiones=decisiones, inicio_por_cartera=inicios))
    assert "Revisar" in m and "solo 0 decisiones en 3 días" in m
