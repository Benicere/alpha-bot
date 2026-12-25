"""Tests de la conversación con DeepSeek, con la API simulada.

Lo que protegen:
- que el `reasoning_content` vuelva en el pedido siguiente (si no, la API real
  contesta 400 en cuanto el modelo usa una herramienta);
- que la cartera SIN internet no pueda buscar aunque lo intente: si pudiera, la
  comparación entre las carteras 1 y 2 no mediría nada;
- que una decisión mal armada vuelva al modelo para que la corrija, y que los
  errores de cuenta (clave, saldo) se distingan de un error pasajero;
- que la clave se lea del .env en cada llamada, sin reiniciar.
"""

import json

import pytest

from src.llm_trader import cerebro as cerebro_mod
from src.llm_trader import consigna, core
from src.llm_trader.cerebro import Cerebro

PRECIOS = {"entrada_cache": 0.006, "entrada": 0.30, "salida": 1.20,
           "busqueda_por_mil": 0.75, "lectura_por_mil": 0.75}


def _decision_ok():
    return {"resumen": "Todo tranquilo.", "activos": [
        {"activo": c, "peso_objetivo": 0.1, "prob_sube_manana": 0.5, "horizonte": "meses",
         "tesis": "porque sí", "cambiaria_si": "nada"} for c in core.CLAVES]}


def _respuesta(tool_calls=None, contenido="", razonamiento="pienso...", uso=None):
    msg = {"role": "assistant", "content": contenido, "reasoning_content": razonamiento}
    if tool_calls:
        msg["tool_calls"] = tool_calls
    return {"model": "deepseek-v4.1-flash", "choices": [{"message": msg}],
            "usage": uso or {"prompt_tokens": 1000, "prompt_cache_hit_tokens": 0,
                             "prompt_cache_miss_tokens": 1000, "completion_tokens": 500}}


def _llamada(nombre, args, i="c1"):
    return {"id": i, "type": "function",
            "function": {"name": nombre, "arguments": json.dumps(args)}}


class _Falso(Cerebro):
    """Cerebro con la red reemplazada por respuestas en fila."""

    def __init__(self, respuestas):
        super().__init__(PRECIOS)
        self.respuestas = list(respuestas)
        self.pedidos = []

    async def _pedir(self, clave, metodo, ruta, cuerpo=None):
        self.pedidos.append((ruta, json.loads(json.dumps(cuerpo)) if cuerpo else None))
        r = self.respuestas.pop(0)
        if isinstance(r, tuple):
            return r
        return 200, r, json.dumps(r)


@pytest.fixture(autouse=True)
def sin_esperas(monkeypatch):
    monkeypatch.setattr(cerebro_mod, "ESPERAS_REINTENTO", (0, 0))


async def _decidir(c, variante="deepseek_internet"):
    return await c.decidir("clave", variante, "sistema", "mensaje",
                           consigna.herramientas(variante))


@pytest.mark.asyncio
async def test_busca_y_decide_devolviendo_el_razonamiento():
    c = _Falso([
        _respuesta([_llamada("buscar_en_internet", {"consulta": "FOMC noviembre 2026"})],
                   razonamiento="primero busco"),
        {"results": [{"title": "La Fed", "url": "https://x", "date": "2026-11-01",
                      "summary": "mantuvo tasas"}]},
        _respuesta([_llamada("registrar_decision", _decision_ok(), "c2")]),
    ])
    r = await _decidir(c)

    assert r.estado == "ok" and r.decision is not None
    assert r.consultas == [{"tipo": "busqueda", "texto": "FOMC noviembre 2026", "ok": True}]
    assert c.pedidos[1][0] == "/v1/tools/search"
    # El segundo pedido de chat lleva el mensaje del asistente con su razonamiento
    segundo = c.pedidos[2][1]["messages"]
    asistente = [m for m in segundo if m["role"] == "assistant"][0]
    assert asistente["reasoning_content"] == "primero busco"
    assert asistente["tool_calls"][0]["function"]["name"] == "buscar_en_internet"
    assert any(m["role"] == "tool" and "La Fed" in m["content"] for m in segundo)
    assert r.modelo == "deepseek-v4.1-flash"
    assert r.costo_usd > 0


@pytest.mark.asyncio
async def test_sin_internet_no_puede_buscar_aunque_lo_intente():
    c = _Falso([
        _respuesta([_llamada("buscar_en_internet", {"consulta": "noticias"})]),
        _respuesta([_llamada("registrar_decision", _decision_ok(), "c2")]),
    ])
    r = await _decidir(c, "deepseek_precio")

    assert r.estado == "ok"
    assert all(ruta == "/chat/completions" for ruta, _ in c.pedidos), "no debió buscar"
    assert r.consultas == []
    tool = [m for m in c.pedidos[1][1]["messages"] if m["role"] == "tool"][0]
    assert "no está disponible" in tool["content"]
    nombres = [h["function"]["name"] for h in c.pedidos[0][1]["tools"]]
    assert nombres == ["registrar_decision"]


@pytest.mark.asyncio
async def test_decision_mal_armada_vuelve_al_modelo_para_corregir():
    mala = _decision_ok()
    mala["activos"] = mala["activos"][:3]
    c = _Falso([
        _respuesta([_llamada("registrar_decision", mala)]),
        _respuesta([_llamada("registrar_decision", _decision_ok(), "c2")]),
    ])
    r = await _decidir(c)
    assert r.estado == "ok" and r.rondas == 2
    tool = [m for m in c.pedidos[1][1]["messages"] if m["role"] == "tool"][0]
    assert tool["content"].startswith("ERROR: faltan activos")


@pytest.mark.asyncio
async def test_si_nunca_registra_la_decision_se_rinde():
    c = _Falso([_respuesta(contenido="creo que BTC sube")] * core.MAX_RONDAS)
    r = await _decidir(c)
    assert r.estado == "respuesta_invalida" and r.decision is None
    assert r.rondas == core.MAX_RONDAS


@pytest.mark.asyncio
@pytest.mark.parametrize("status, estado", [(401, "clave_invalida"), (402, "sin_saldo")])
async def test_errores_de_cuenta_se_distinguen(status, estado):
    c = _Falso([(status, {"error": "x"}, "x")])
    r = await _decidir(c)
    assert r.estado == estado
    assert len(c.pedidos) == 1, "un error de cuenta no se reintenta"


@pytest.mark.asyncio
async def test_error_pasajero_se_reintenta():
    c = _Falso([(503, None, "caído"),
                _respuesta([_llamada("registrar_decision", _decision_ok())])])
    r = await _decidir(c)
    assert r.estado == "ok" and len(c.pedidos) == 2


@pytest.mark.asyncio
async def test_tope_por_decision_corta_el_bucle():
    caro = {"prompt_tokens": 0, "prompt_cache_miss_tokens": 0,
            "completion_tokens": 1_000_000}      # $0,60 fuera de pico: más que el tope
    c = _Falso([_respuesta([_llamada("buscar_en_internet", {"consulta": "x"})], uso=caro)])
    r = await _decidir(c)
    assert r.estado == "tope_por_decision"
    assert len(c.pedidos) == 1, "no debió ejecutar la búsqueda después de pasarse"


@pytest.mark.asyncio
async def test_la_decision_que_llega_en_la_ronda_que_cruza_el_tope_no_se_tira():
    """
    Ya está pagada. Antes se cortaba sin leerla: el intento contaba como fallido y
    se reintentaba, pagando otra conversación entera para reemplazarla.
    """
    caro = {"prompt_tokens": 0, "prompt_cache_miss_tokens": 0,
            "completion_tokens": 1_000_000}
    c = _Falso([_respuesta([_llamada("buscar_en_internet", {"consulta": "x"}, "c1"),
                            _llamada("registrar_decision", _decision_ok(), "c2")], uso=caro)])
    r = await _decidir(c)
    assert r.estado == "ok" and r.decision is not None
    assert len(c.pedidos) == 1, "la búsqueda de esa misma ronda no se paga"


@pytest.mark.asyncio
async def test_saldo():
    c = _Falso([{"is_available": True, "balance_infos": [
        {"currency": "USD", "total_balance": "4.73", "granted_balance": "0",
         "topped_up_balance": "4.73"}]}])
    assert await c.consultar_saldo("k") == ("ok", 4.73, "USD")

    c = _Falso([{"is_available": False, "balance_infos": [
        {"currency": "USD", "total_balance": "0.00"}]}])
    assert (await c.consultar_saldo("k"))[0] == "sin_saldo"

    c = _Falso([(401, None, "")])
    assert (await c.consultar_saldo("k"))[0] == "clave_invalida"


def test_la_clave_se_relee_del_env_en_cada_llamada(tmp_path, monkeypatch):
    monkeypatch.setattr(cerebro_mod, "PROJECT_ROOT", tmp_path)
    monkeypatch.delenv("DEEPSEEK_API_KEY", raising=False)
    env = tmp_path / ".env"
    env.write_text("TELEGRAM_BOT_TOKEN=x\n", encoding="utf-8")
    assert cerebro_mod.leer_clave() is None

    env.write_text('TELEGRAM_BOT_TOKEN=x\nDEEPSEEK_API_KEY="sk-123"\n', encoding="utf-8")
    assert cerebro_mod.leer_clave() == "sk-123", "la clave nueva tiene que verse sin reiniciar"

    env.write_text("DEEPSEEK_API_KEY=\n", encoding="utf-8")
    assert cerebro_mod.leer_clave() is None, "vacía es lo mismo que no tenerla"
