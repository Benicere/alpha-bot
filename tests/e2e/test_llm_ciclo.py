"""
E2E del trader DeepSeek contra un PostgreSQL de verdad.

DeepSeek y el mercado están simulados (no se gasta plata ni se depende de Yahoo);
la base, las migraciones y TODO el SQL son los reales. Es a propósito: el ciclo
del día son quince consultas distintas, y un mock de la base solo diría lo que
el test quiere oír.

Lo que se verifica, en el orden en que pasa en la vida real:
1. Sin clave: queda anotado una vez por día y NO arranca nada, ni los controles.
2. Llega la clave: las cinco carteras arrancan juntas; cripto se compra ya, los
   ETFs quedan esperando la apertura. La 5 vende en corto de verdad.
3. Una segunda vuelta el mismo día no decide de nuevo (lo que le pasaba al trend
   en cada reinicio, F5-A).
4. A la mañana siguiente, los ETFs se compran AL PRECIO DE APERTURA.
5. Un reinicio reconstruye las cinco carteras idénticas desde la base (cortos incluidos).
6. Las predicciones se resuelven cuando vence su plazo.
7. Las filas que solo avisan (sin clave) no gastan los intentos del día.
8. El fin de semana no repite predicciones de ETFs: es la misma muestra.
9. Una cartera que se suma con el experimento en marcha (la 5, el 11/11/2026)
   arranca sola, cuenta sus propios días y no se fotografía antes.
10. La 6 se apalanca de verdad (efectivo negativo), paga interés por el tiempo
    que debió, y un reinicio la reconstruye con los intereses incluidos.
"""

from __future__ import annotations

from datetime import UTC, datetime, timedelta

import pytest
import pytest_asyncio

from src.llm_trader import cerebro as cerebro_mod
from src.llm_trader import ciclo, core, ejecucion, loop
from src.llm_trader.portfolio import CarteraLLM

pytestmark = [pytest.mark.e2e, pytest.mark.asyncio]

NY = core.NUEVA_YORK
LUNES_1700 = datetime(2026, 11, 2, 17, 0, tzinfo=NY).astimezone(UTC)
PRECIOS = {"BTC": 70_000.0, "ETH": 2_500.0, "SPY": 600.0, "QQQ": 500.0,
           "GLD": 250.0, "TLT": 90.0, "USO": 75.0}
APERTURA_MARTES = {"SPY": 606.0, "QQQ": 505.0, "GLD": 251.0, "TLT": 89.0, "USO": 76.0}
TABLAS = ("llm_trades", "llm_snapshots", "llm_decisiones", "llm_predicciones",
          "llm_pendientes", "llm_intereses")


def _barras(clave: str, hasta: datetime, dias: int = 300) -> list[core.Barra]:
    """Una rampa suave de `dias` sesiones que termina en el precio de hoy."""
    cripto = core.POR_CLAVE[clave].tipo == "cripto"
    out, d = [], hasta.astimezone(NY).date()
    while len(out) < dias:
        if cripto or d.weekday() < 5:
            inicio = (datetime(d.year, d.month, d.day, tzinfo=UTC) if cripto else
                      datetime(d.year, d.month, d.day, 9, 30, tzinfo=NY).astimezone(UTC))
            px = PRECIOS[clave] * (0.9995 ** len(out))
            out.append(core.Barra(inicio, d, px, px))
        d -= timedelta(days=1)
    return list(reversed(out))


class _Mercado:
    def __init__(self):
        self.velas = {c: _barras(c, LUNES_1700) for c in core.CLAVES}

    async def precios(self, claves=core.CLAVES):
        return {c: PRECIOS[c] for c in claves}

    async def barras(self, clave, dias=core.DIAS_HISTORIA):
        return self.velas[clave][-dias:]

    async def wall_street_abierto(self):
        return False

    def abre_el_martes(self):
        for c, ap in APERTURA_MARTES.items():
            inicio = datetime(2026, 11, 3, 9, 30, tzinfo=NY).astimezone(UTC)
            self.velas[c].append(core.Barra(inicio, inicio.astimezone(NY).date(), ap, ap * 1.01))


PESOS = {
    "deepseek_internet": {"BTC": 0.30, "SPY": 0.20, "GLD": 0.10},
    "deepseek_precio": {"ETH": 0.15, "QQQ": 0.25},
    # La 5: corta BTC ya (cripto) y SPY en la apertura, y compra oro.
    "deepseek_cortos": {"BTC": -0.30, "SPY": -0.20, "GLD": 0.20},
    # La 6: 150% BTC y 30% corto en ETH ya (1,8x), y 100% SPY en la apertura (2,8x).
    "deepseek_apalancado": {"BTC": 1.50, "ETH": -0.30, "SPY": 1.00},
}


class _Cerebro:
    def __init__(self):
        self.llamadas: list[str] = []
        self.mensajes: dict[str, str] = {}

    async def consultar_saldo(self, clave):
        return "ok", 5.0, "USD"

    async def decidir(self, clave, variante, sistema, mensaje, herramientas):
        self.llamadas.append(variante)
        self.mensajes[variante] = mensaje
        assert "TU CARTERA" in mensaje and "BTC" in mensaje
        cortos = variante in core.CON_CORTOS
        assert ("vendido en corto" in sistema) == cortos
        assert any(h["function"]["name"] == "buscar_en_internet" for h in herramientas) \
            == (variante in core.CON_INTERNET)
        d, err = core.validar_decision({"resumen": f"lectura de {variante}", "activos": [
            {"activo": c, "peso_objetivo": PESOS[variante].get(c, 0.0),
             "prob_sube_manana": 0.6, "horizonte": "semanas", "tesis": "t",
             "cambiaria_si": "c"} for c in core.CLAVES]}, cortos=cortos,
            tope=core.tope_de(variante))
        assert err is None
        return cerebro_mod.Resultado(
            estado="ok", decision=d, modelo="deepseek-v4.1-flash", costo_usd=0.02,
            rondas=3, consultas=[{"tipo": "busqueda", "texto": "fed", "ok": True}]
            if variante in core.CON_INTERNET else [])


class _CerebroQueFalla(_Cerebro):
    """Falla las primeras `fallas` llamadas de cada cartera, como un timeout."""

    def __init__(self, fallas: int):
        super().__init__()
        self.fallas = fallas

    async def decidir(self, clave, variante, sistema, mensaje, herramientas):
        if self.llamadas.count(variante) < self.fallas:
            self.llamadas.append(variante)
            return cerebro_mod.Resultado(estado="error", error="timeout", duracion_s=30.0)
        return await super().decidir(clave, variante, sistema, mensaje, herramientas)


@pytest_asyncio.fixture
async def limpio(db_e2e):
    for t in TABLAS:
        await db_e2e.execute(f"TRUNCATE {t} RESTART IDENTITY CASCADE")
    return db_e2e


def _carteras():
    return {v: CarteraLLM(v, 1000.0) for v in core.VARIANTES}


async def _contar(db, tabla, donde="TRUE", params=()):
    r = await db.fetch_one(f"SELECT COUNT(*) AS n FROM {tabla} WHERE {donde}", params)
    return int(r["n"])


async def test_sin_clave_no_arranca_nada(limpio, monkeypatch, cfg_e2e):
    db = limpio
    monkeypatch.setattr(cerebro_mod, "leer_clave", lambda: None)
    mercado, cerebro, carteras = _Mercado(), _Cerebro(), _carteras()

    await ciclo.ciclo_diario(cfg_e2e, mercado, cerebro, carteras, None, LUNES_1700)
    await ciclo.ciclo_diario(cfg_e2e, mercado, cerebro, carteras, None,
                             LUNES_1700 + timedelta(minutes=15))

    assert await _contar(db, "llm_decisiones", "estado = 'sin_clave'") == 4, \
        "una fila por día y por cartera de DeepSeek, no una por vuelta"
    for t in ("llm_trades", "llm_snapshots", "llm_pendientes"):
        assert await _contar(db, t) == 0, f"{t}: sin clave no arranca ninguna cartera"
    assert cerebro.llamadas == []
    assert await ciclo.inicio_del_experimento() is None


async def test_el_experimento_completo(limpio, monkeypatch, cfg_e2e):
    db = limpio
    monkeypatch.setattr(cerebro_mod, "leer_clave", lambda: "sk-prueba")
    mercado, cerebro, carteras = _Mercado(), _Cerebro(), _carteras()

    # ── 2. Arranque: las seis juntas ───────────────────────────────────────
    await ciclo.ciclo_diario(cfg_e2e, mercado, cerebro, carteras, None, LUNES_1700)

    assert sorted(cerebro.llamadas) == ["deepseek_apalancado", "deepseek_cortos",
                                        "deepseek_internet", "deepseek_precio"]
    filas = await db.fetch_all("SELECT variante, estado FROM llm_decisiones ORDER BY id")
    assert {f["variante"] for f in filas} == set(core.VARIANTES)
    assert all(f["estado"] == "ok" for f in filas)
    assert await ciclo.inicio_del_experimento() is not None

    # Cripto ya comprada; ETFs esperando la apertura.
    assert carteras["deepseek_internet"].tenencias.get("BTC", 0) > 0
    assert carteras["deepseek_precio"].tenencias.get("ETH", 0) > 0
    assert carteras["comprar_y_esperar"].tenencias.keys() == {"BTC", "ETH"}
    assert all(core.POR_CLAVE[a].tipo == "cripto"
               for c in carteras.values() for a in c.tenencias)

    # La 5 quedó corta en BTC: cantidad negativa, y el efectivo sumó la venta.
    c5 = carteras["deepseek_cortos"]
    assert c5.tenencias["BTC"] == pytest.approx(-300 / PRECIOS["BTC"], rel=1e-3)
    assert c5.efectivo == pytest.approx(1300 - 300 * core.costo_por_lado("BTC"), rel=1e-6)
    assert c5.equity(PRECIOS) == pytest.approx(1000 - 300 * core.costo_por_lado("BTC"))
    venta = await db.fetch_one(
        "SELECT lado FROM llm_trades WHERE variante = 'deepseek_cortos' AND activo = 'BTC'")
    assert venta["lado"] == "VENTA"
    pend = await db.fetch_all(
        "SELECT DISTINCT activo FROM llm_pendientes WHERE estado = 'pendiente'")
    assert {p["activo"] for p in pend} <= set(APERTURA_MARTES)

    # Un snapshot por cartera, todas cerca de los $1.000 (solo pagaron comisión).
    snaps = await db.fetch_all("SELECT variante, equity FROM llm_snapshots")
    assert {s["variante"] for s in snaps} == set(core.VARIANTES)
    assert all(990 < float(s["equity"]) <= 1000 for s in snaps)

    # Siete predicciones por cada cartera de DeepSeek.
    assert await _contar(db, "llm_predicciones") == 28

    # La 6 se apalancó: compró BTC con plata prestada y quedó corta en ETH.
    c6 = carteras["deepseek_apalancado"]
    assert c6.efectivo < 0, "compró más de lo que tenía: el efectivo es deuda"
    assert c6.margen(PRECIOS).apalancamiento == pytest.approx(1.8, abs=0.01)
    assert c6.tenencias["ETH"] < 0

    # ── 3. Otra vuelta el mismo día: no decide de nuevo ─────────────────────
    await ciclo.ciclo_diario(cfg_e2e, mercado, cerebro, carteras, None,
                             LUNES_1700 + timedelta(minutes=15))
    assert len(cerebro.llamadas) == 4
    assert await _contar(db, "llm_decisiones") == 6

    # ── 4. Martes 10:00: los ETFs se compran al precio de APERTURA ──────────
    mercado.abre_el_martes()
    martes = datetime(2026, 11, 3, 10, 0, tzinfo=NY).astimezone(UTC)
    assert await ejecucion.hay_ejecutables(martes)
    n = await ejecucion.ejecutar_pendientes(mercado, carteras, martes)
    assert n > 0
    spy = await db.fetch_one(
        "SELECT precio, timestamp FROM llm_trades WHERE variante = 'deepseek_internet' "
        "AND activo = 'SPY'")
    assert float(spy["precio"]) == APERTURA_MARTES["SPY"]
    assert spy["timestamp"] == datetime(2026, 11, 3, 9, 30, tzinfo=NY)
    assert await _contar(db, "llm_pendientes", "estado = 'pendiente'") == 0
    assert set(carteras["comprar_y_esperar"].tenencias) == set(core.CLAVES)
    spy5 = await db.fetch_one(
        "SELECT lado, precio FROM llm_trades WHERE variante = 'deepseek_cortos' "
        "AND activo = 'SPY'")
    assert spy5["lado"] == "VENTA" and float(spy5["precio"]) == APERTURA_MARTES["SPY"]
    assert carteras["deepseek_cortos"].tenencias["SPY"] < 0
    pesos5 = carteras["deepseek_cortos"].pesos({**PRECIOS, **APERTURA_MARTES})
    assert sum(abs(p) for p in pesos5.values()) == pytest.approx(0.70, abs=0.01), \
        "exposición bruta = lo decidido: 30% + 20% cortos y 20% comprado"
    m6 = carteras["deepseek_apalancado"].margen({**PRECIOS, **APERTURA_MARTES})
    assert m6.apalancamiento == pytest.approx(2.8, abs=0.03), "SPY entró en la apertura"
    # Antes de comprar SPY se cobró la noche: de lunes 17:00 a martes 10:00 con
    # la deuda de 0,8x que dejó la cripto.
    intereses = carteras["deepseek_apalancado"].intereses
    assert intereses == pytest.approx(800 * 0.08 * 17 / 8760, rel=0.02)

    # ── 5. Reinicio: las carteras se reconstruyen idénticas ─────────────────
    for v, original in carteras.items():
        nueva = CarteraLLM(v, 1000.0)
        await nueva.init()
        assert nueva.efectivo == pytest.approx(original.efectivo)
        assert nueva.tenencias.keys() == original.tenencias.keys()
        for a, q in original.tenencias.items():
            assert nueva.tenencias[a] == pytest.approx(q)
        assert nueva.intereses == pytest.approx(original.intereses), \
            f"{v}: los intereses salen de la base, no de la memoria"
        if v not in core.CON_APALANCAMIENTO:
            assert nueva.efectivo >= 0, f"{v}: nunca puede quedar efectivo negativo"

    # ── 6. Martes 17:00: vencen las predicciones del lunes ──────────────────
    martes_tarde = datetime(2026, 11, 3, 17, 0, tzinfo=NY).astimezone(UTC)
    resueltas = await loop.resolver_predicciones(mercado, martes_tarde)
    assert resueltas == 28
    spy_pred = await db.fetch_one(
        "SELECT precio_final, subio FROM llm_predicciones WHERE activo = 'SPY' LIMIT 1")
    assert float(spy_pred["precio_final"]) == pytest.approx(APERTURA_MARTES["SPY"] * 1.01)
    assert spy_pred["subio"] is True

    # ── Y el martes a las 16:45 vuelve a decidir, una vez ───────────────────
    await ciclo.ciclo_diario(cfg_e2e, mercado, cerebro, carteras, None,
                             datetime(2026, 11, 3, 16, 45, tzinfo=NY).astimezone(UTC))
    assert len(cerebro.llamadas) == 8
    assert await _contar(db, "llm_decisiones", "variante = 'azar'") == 2
    assert await _contar(db, "llm_decisiones", "variante = 'comprar_y_esperar'") == 1, \
        "comprar y esperar decide una sola vez en toda su vida"


async def test_los_avisos_no_gastan_intentos(limpio, monkeypatch, cfg_e2e):
    """
    Sin clave a las 17:00 queda un aviso. La clave llega después y DeepSeek falla
    dos veces: todavía queda el tercer intento. Antes el aviso contaba como
    intento, y ese día terminaba sin decisión.
    """
    db = limpio
    clave: dict[str, str | None] = {"v": None}
    monkeypatch.setattr(cerebro_mod, "leer_clave", lambda: clave["v"])
    mercado, cerebro, carteras = _Mercado(), _CerebroQueFalla(fallas=2), _carteras()

    await ciclo.ciclo_diario(cfg_e2e, mercado, cerebro, carteras, None, LUNES_1700)
    clave["v"] = "sk-prueba"
    for vuelta in range(1, 4):
        await ciclo.ciclo_diario(cfg_e2e, mercado, cerebro, carteras, None,
                                 LUNES_1700 + timedelta(minutes=15 * vuelta))

    assert await ciclo.inicio_del_experimento() is not None
    for v in core.VARIANTES_LLM:
        assert await _contar(db, "llm_decisiones", "variante = %s AND estado = 'ok'",
                             (v,)) == 1, f"{v}: el tercer intento tenía que existir"


async def test_el_fin_de_semana_no_repite_predicciones_de_etfs(limpio, monkeypatch, cfg_e2e):
    """
    Viernes, sábado y domingo predicen el cierre del lunes contra el del viernes:
    es UNA muestra. Contarla tres veces achicaría el intervalo de confianza del
    criterio principal sin que haya más evidencia.
    """
    db = limpio
    monkeypatch.setattr(cerebro_mod, "leer_clave", lambda: "sk-prueba")
    viernes = datetime(2026, 11, 6, 17, 0, tzinfo=NY).astimezone(UTC)
    mercado, cerebro, carteras = _Mercado(), _Cerebro(), _carteras()
    mercado.velas = {c: _barras(c, viernes) for c in core.CLAVES}

    for dias in range(3):
        await ciclo.ciclo_diario(cfg_e2e, mercado, cerebro, carteras, None,
                                 viernes + timedelta(days=dias))

    assert len(cerebro.llamadas) == 12, "decide los tres días, cripto opera igual"
    donde = "variante = 'deepseek_internet' AND sesion_ref IS {} NULL"
    assert await _contar(db, "llm_predicciones", donde.format("NOT")) == 5, \
        "una predicción por ETF y por sesión, no una por día"
    assert await _contar(db, "llm_predicciones", donde.format("")) == 6, \
        "las de cripto sí son tres días distintos: dos por día"


async def test_la_cartera_5_se_suma_con_el_experimento_en_marcha(limpio, monkeypatch, cfg_e2e):
    """
    Así pasó en la vida real: las cuatro primeras arrancaron el 02/11 y la 5 se
    agregó el 11/11. El lunes deciden sin la 5; el martes la 5 arranca sola, en
    su día 1, sin que los controles vuelvan a arrancar y sin fotos de $1.000
    quietos antes de su primera decisión.
    """
    db = limpio
    monkeypatch.setattr(cerebro_mod, "leer_clave", lambda: "sk-prueba")
    monkeypatch.setattr(core, "VARIANTES_LLM", ("deepseek_internet", "deepseek_precio"))
    mercado, cerebro, carteras = _Mercado(), _Cerebro(), _carteras()

    await ciclo.ciclo_diario(cfg_e2e, mercado, cerebro, carteras, None, LUNES_1700)
    assert "deepseek_cortos" not in cerebro.llamadas
    await loop.tomar_snapshots(mercado, carteras)
    assert await _contar(db, "llm_snapshots", "variante = 'deepseek_cortos'") == 0, \
        "sin decisión no hay foto: serían $1.000 quietos que nadie decidió"

    monkeypatch.setattr(core, "VARIANTES_LLM",
                        ("deepseek_internet", "deepseek_precio", "deepseek_cortos"))
    martes = datetime(2026, 11, 3, 16, 45, tzinfo=NY).astimezone(UTC)
    await ciclo.ciclo_diario(cfg_e2e, mercado, cerebro, carteras, None, martes)

    assert cerebro.llamadas.count("deepseek_cortos") == 1
    assert "Día 1 del experimento" in cerebro.mensajes["deepseek_cortos"]
    assert "Día 2 del experimento" in cerebro.mensajes["deepseek_internet"]
    assert await _contar(db, "llm_decisiones", "variante = 'comprar_y_esperar'") == 1, \
        "los controles no vuelven a arrancar"
    assert await _contar(db, "llm_snapshots", "variante = 'deepseek_cortos'") == 1
    assert carteras["deepseek_cortos"].tenencias["BTC"] < 0


async def test_la_6_liquidada_lo_ve_al_dia_siguiente(limpio, monkeypatch, cfg_e2e):
    """
    La liquidación de punta a punta, con la base de verdad: es una fila más de
    llm_decisiones (estado 'liquidacion'), cierra la cripto, cancela lo que
    esperaba la apertura, no se repite, sobrevive un reinicio, no le quita a la
    6 la decisión del día y al día siguiente DeepSeek se entera.
    """
    from src.llm_trader import vigia

    db = limpio
    monkeypatch.setattr(cerebro_mod, "leer_clave", lambda: "sk-prueba")
    mercado, cerebro, carteras = _Mercado(), _Cerebro(), _carteras()
    await ciclo.ciclo_diario(cfg_e2e, mercado, cerebro, carteras, None, LUNES_1700)
    c6 = carteras["deepseek_apalancado"]
    assert c6.margen(PRECIOS).apalancamiento == pytest.approx(1.8, abs=0.01)

    # BTC a la mitad esa noche: con 150% comprado y 30% corto en ETH, el margen
    # queda debajo del 25%.
    crash = {**PRECIOS, "BTC": PRECIOS["BTC"] * 0.5}
    noche = LUNES_1700 + timedelta(hours=5)
    assert core.hay_que_liquidar(c6.margen(crash))
    assert await vigia.liquidar(c6, crash, False, noche, None)
    assert c6.tenencias == {}, "BTC y ETH cerrados; SPY nunca llegó a comprarse"
    liq = await db.fetch_one(
        "SELECT id, resumen FROM llm_decisiones WHERE variante = 'deepseek_apalancado' "
        "AND estado = 'liquidacion'")
    assert liq is not None and "LIQUIDADA" in liq["resumen"]
    pend = await db.fetch_all(
        "SELECT decision_id, peso_objetivo FROM llm_pendientes "
        "WHERE variante = 'deepseek_apalancado' AND estado = 'pendiente'")
    assert pend and all(p["decision_id"] == liq["id"] and float(p["peso_objetivo"]) == 0
                        for p in pend), "el SPY de la decisión se canceló"
    assert not await vigia.liquidar(c6, crash, False, noche + timedelta(seconds=1), None)
    assert await _contar(db, "llm_decisiones", "estado = 'liquidacion'") == 1

    nueva = CarteraLLM("deepseek_apalancado", 1000.0)
    await nueva.init()
    assert nueva.efectivo == pytest.approx(c6.efectivo) and nueva.tenencias == {}

    martes = datetime(2026, 11, 3, 16, 45, tzinfo=NY).astimezone(UTC)
    await ciclo.ciclo_diario(cfg_e2e, mercado, cerebro, carteras, None, martes)
    assert cerebro.llamadas.count("deepseek_apalancado") == 2
    assert "TE LIQUIDARON" in cerebro.mensajes["deepseek_apalancado"]
    assert "TE LIQUIDARON" not in cerebro.mensajes["deepseek_cortos"]
