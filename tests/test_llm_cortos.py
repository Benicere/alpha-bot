"""
La cartera 5 (EXP-05): DeepSeek con internet y permiso para vender en corto.

Qué protege este archivo:

1. **Que sumar la 5 no tocó la 1 ni la 2.** EXP-04 está firmado: si cambia una
   coma de lo que reciben, el contador vuelve a cero (ARCHITECTURE.md E3). Las
   huellas de abajo se tomaron con el código del 11/11/2026 ANTES de agregar la
   5. Si este test falla, no se actualiza la huella: se revierte el cambio, o se
   decide a conciencia arrancar EXP-04 de nuevo.
2. Que un peso negativo se acepte solo en la 5, y que el límite sea la suma en
   valor absoluto (100% comprado + 100% corto no es "cero": es apalancamiento x2).
3. Que la cuenta de un corto dé lo que tiene que dar: la venta suma al efectivo,
   la cantidad queda negativa, y el capital baja cuando el activo sube.
"""

from __future__ import annotations

import hashlib
import json
from datetime import UTC, date, datetime

import pytest

from src.llm_trader import consigna, core

AHORA = datetime(2026, 11, 3, 21, 31, tzinfo=UTC)

HUELLAS_EXP04 = {
    "deepseek_internet": "35b3d41dc5448216ec532cba54d70441c5606b445ff2d8faf2a582884fa80fc5",
    "deepseek_precio": "2fde3b12e815b42cc04da2f310d56022cb3fa6bf3eb8799056489f7129dc7021",
}


def _huella(variante: str) -> str:
    mercado = {c: {"indicadores": core.indicadores([100.0 + i for i in range(300)]),
                   "ultimos": [100.0, 101.0], "precio": 101.0} for c in core.CLAVES}
    cartera = {"equity": 1010.0, "efectivo": 500.0, "inicial": 1000.0,
               "pesos": {"BTC": 0.3, "SPY": 0.2}, "pendientes": {"GLD": 0.1}}
    diario = [{"dia": "02/11", "resumen": "algo", "pesos": {"BTC": 0.3}}]
    h = hashlib.sha256()
    h.update(consigna.instrucciones(variante, AHORA, 1000.0).encode())
    h.update(json.dumps(consigna.herramientas(variante), sort_keys=True,
                        ensure_ascii=False).encode())
    h.update(consigna.mensaje_del_dia(AHORA, 3, mercado, cartera, diario, False).encode())
    return h.hexdigest()


@pytest.mark.parametrize("variante", sorted(HUELLAS_EXP04))
def test_la_1_y_la_2_reciben_exactamente_lo_mismo_que_antes_de_la_5(variante):
    assert _huella(variante) == HUELLAS_EXP04[variante], (
        f"cambió lo que recibe {variante}: EXP-04 dejaría de ser lo firmado")


def _activos(pesos: dict[str, float]) -> dict:
    return {"resumen": "r", "activos": [
        {"activo": c, "peso_objetivo": pesos.get(c, 0.0), "prob_sube_manana": 0.4,
         "horizonte": "dias", "tesis": "t", "cambiaria_si": "c"} for c in core.CLAVES]}


def test_un_peso_negativo_solo_vale_en_la_cartera_con_cortos():
    args = _activos({"SPY": -0.3, "GLD": 0.5})
    d, err = core.validar_decision(args)
    assert d is None and "entre 0 y 1" in err
    d, err = core.validar_decision(args, cortos=True)
    assert err is None and d.pesos["SPY"] == -0.3


def test_el_limite_es_la_suma_en_valor_absoluto():
    d, err = core.validar_decision(_activos({"SPY": -1.0, "QQQ": 1.0}), cortos=True)
    assert d is None and "contando los cortos en positivo" in err
    d, err = core.validar_decision(_activos({"SPY": -0.6, "QQQ": 0.6}), cortos=True)
    assert d is None
    d, err = core.validar_decision(_activos({"SPY": -1.5}), cortos=True)
    assert d is None and "entre -1 y 1" in err


def test_un_exceso_de_redondeo_se_escala_sin_dar_vuelta_el_signo():
    d, err = core.validar_decision(_activos({"SPY": -0.52, "GLD": 0.51}), cortos=True)
    assert err is None
    assert d.pesos["SPY"] < 0 < d.pesos["GLD"]
    assert sum(abs(p) for p in d.pesos.values()) == pytest.approx(1.0)


def test_la_consigna_de_la_5_explica_las_dos_caras_del_corto():
    texto = consigna.instrucciones("deepseek_cortos", AHORA, 1000.0)
    assert "vendido en corto" in texto
    assert "esa pérdida no tiene techo" in texto
    assert "Tenés internet" in texto, "la 5 es la 1 con cortos: también busca noticias"
    nombres = [h["function"]["name"] for h in consigna.herramientas("deepseek_cortos")]
    assert nombres == ["buscar_en_internet", "leer_pagina", "registrar_decision"]
    peso = (consigna.herramientas("deepseek_cortos")[-1]["function"]["parameters"]
            ["properties"]["activos"]["items"]["properties"]["peso_objetivo"])
    assert "entre -1 y 1" in peso["description"]


def test_el_mensaje_avisa_que_el_efectivo_incluye_lo_cobrado_por_un_corto():
    mercado = {c: {"indicadores": {}, "ultimos": [1.0], "precio": 1.0} for c in core.CLAVES}
    cartera = {"equity": 1000.0, "efectivo": 1300.0, "inicial": 1000.0,
               "pesos": {"BTC": -0.3}, "pendientes": {}}
    texto = consigna.mensaje_del_dia(AHORA, 1, mercado, cartera, [], False)
    assert "BTC: -30.0%" in texto
    assert "vender en corto" in texto


@pytest.mark.asyncio
async def test_la_cuenta_de_un_corto(db_falsa):
    from src.llm_trader.portfolio import CarteraLLM

    c = CarteraLLM("deepseek_cortos", 1000.0)
    tasa = core.costo_por_lado("BTC")
    assert await c.operar("BTC", -300.0, 100.0, "corto")
    assert c.tenencias["BTC"] == pytest.approx(-3.0)
    assert c.efectivo == pytest.approx(1300 - 300 * tasa)
    assert c.equity({"BTC": 100.0}) == pytest.approx(1000 - 300 * tasa)
    # BTC sube 10%: el corto pierde $30.
    assert c.equity({"BTC": 110.0}) == pytest.approx(1000 - 300 * tasa - 30)
    # BTC baja 10%: el corto gana $30.
    assert c.equity({"BTC": 90.0}) == pytest.approx(1000 - 300 * tasa + 30)
    # Recomprar a 90 cierra el corto con la ganancia en el efectivo.
    assert await c.operar("BTC", 270.0, 90.0, "cerrar")
    assert "BTC" not in c.tenencias
    assert c.efectivo == pytest.approx(1000 + 30 - 300 * tasa - 270 * tasa)


@pytest.mark.asyncio
async def test_las_carteras_sin_cortos_siguen_sin_poder_cortar(db_falsa):
    from src.llm_trader.portfolio import CarteraLLM

    for v in ("deepseek_internet", "deepseek_precio", "azar", "comprar_y_esperar"):
        c = CarteraLLM(v, 1000.0)
        assert not await c.operar("BTC", -300.0, 100.0, "corto")
        assert c.tenencias == {} and c.efectivo == 1000.0


@pytest.mark.asyncio
async def test_la_baranda_no_deja_un_corto_mas_grande_que_el_efectivo(db_falsa):
    from src.llm_trader.portfolio import CarteraLLM

    c = CarteraLLM("deepseek_cortos", 1000.0)
    assert await c.operar("BTC", -5000.0, 100.0, "algo llegó mal")
    assert c.tenencias["BTC"] == pytest.approx(-10.0), "se recortó a los $1.000 de efectivo"


def test_el_telegram_muestra_el_corto_y_el_efectivo_bien():
    from src.llm_trader import cerebro as cerebro_mod
    from src.llm_trader import ciclo

    d, _ = core.validar_decision(_activos({"SPY": -0.3, "GLD": 0.5}), cortos=True)
    res = cerebro_mod.Resultado(estado="ok", decision=d)
    texto = ciclo.mensaje_telegram(date(2026, 11, 11), {"deepseek_cortos": res}, {}, {},
                                   None, False, 0.0, None, None, None)
    assert "SPY -30" in texto and "GLD 50" in texto
    assert "efectivo 20 (%)" in texto, "el corto ocupa capital: 100 - 30 - 50 = 20"
    assert "negativo = corto" in texto
