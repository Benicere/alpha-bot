"""
Trader DeepSeek — adapter de la API de DeepSeek (I/O: red).

Lo que hace:
- `leer_clave()`: lee DEEPSEEK_API_KEY del .env EN CADA VUELTA, no al arrancar.
  Así, cuando el dueño carga la clave, el bot la toma solo en la próxima vuelta
  del loop, sin reiniciar nada.
- `decidir()`: una conversación con herramientas. El modelo puede buscar en
  internet y leer páginas (con la API de Search y Fetch de la propia DeepSeek) y
  termina llamando a `registrar_decision`, que se valida con core.validar_decision.
  Si viene mal, el error vuelve al modelo para que corrija.
- `consultar_saldo()`: cuánta plata queda en la cuenta.

Detalles de la API que importan (api-docs.deepseek.com, leído el 02/11/2026):
- En modo razonamiento con herramientas, el `reasoning_content` de cada respuesta
  tiene que volver COMPLETO en todos los pedidos siguientes; si no, la API
  contesta 400. Por eso se reenvía el mensaje del asistente tal cual vino.
- La API manda líneas en blanco mientras piensa, para mantener viva la conexión.
  Se lee el cuerpo como texto y se parsea después (json.loads ignora espacios).

La clave nunca se loguea ni se guarda en la base.
"""

from __future__ import annotations

import asyncio
import json
import logging
import os
import time
from dataclasses import dataclass, field
from datetime import UTC, datetime

import aiohttp
from dotenv import dotenv_values

from src.config import PROJECT_ROOT
from src.llm_trader import core

log = logging.getLogger("alpha_bot.llm_trader.cerebro")

BASE_URL = "https://api.deepseek.com"
# Reintentos ante fallas pasajeras (429 y 5xx, o la red). Las demás no se arreglan
# reintentando y se informan enseguida.
ESPERAS_REINTENTO = (5, 20)
REINTENTABLES = {429, 500, 502, 503, 504}


def leer_clave() -> str | None:
    """
    La clave de DeepSeek, leída del .env cada vez. None si todavía no está.

    Se lee el archivo antes que el entorno a propósito: el entorno se carga una
    sola vez al arrancar el proceso, y la clave puede aparecer después.
    """
    try:
        valores = dotenv_values(PROJECT_ROOT / ".env")
    except Exception:
        valores = {}
    clave = valores.get("DEEPSEEK_API_KEY") or os.environ.get("DEEPSEEK_API_KEY") or ""
    clave = clave.strip().strip('"').strip("'")
    return clave or None


class ErrorDeepSeek(Exception):
    def __init__(self, estado: str, detalle: str):
        super().__init__(detalle)
        self.estado = estado        # clave_invalida | sin_saldo | error


@dataclass
class Resultado:
    estado: str                     # ok | clave_invalida | sin_saldo | respuesta_invalida
                                    # | tope_por_decision | error
    decision: core.Decision | None = None
    modelo: str | None = None
    costo_usd: float = 0.0
    tokens_entrada: int = 0
    tokens_cache: int = 0
    tokens_salida: int = 0
    rondas: int = 0
    consultas: list[dict] = field(default_factory=list)   # lo que buscó y leyó
    error: str | None = None
    razonamiento: str | None = None
    duracion_s: float = 0.0


class Cerebro:
    def __init__(self, precios: dict, base_url: str = BASE_URL):
        # precios = config/infra.yaml > deepseek.precios (hora pico, por millón)
        self.precios = precios
        self.base_url = base_url.rstrip("/")
        self._http: aiohttp.ClientSession | None = None

    async def init(self) -> None:
        # 15 minutos de tope: el servidor corta a los 10 si no empezó a pensar, y
        # pensar con razonamiento puede llevar varios minutos más.
        self._http = aiohttp.ClientSession(
            timeout=aiohttp.ClientTimeout(total=900, sock_connect=30))

    async def close(self) -> None:
        if self._http:
            await self._http.close()
            self._http = None

    async def _pedir(self, clave: str, metodo: str, ruta: str,
                     cuerpo: dict | None = None) -> tuple[int, dict | None, str]:
        """Un pedido HTTP. Devuelve (status, json o None, texto crudo)."""
        assert self._http is not None, "Cerebro.init() no se llamó"
        headers = {"Authorization": f"Bearer {clave}", "Content-Type": "application/json"}
        async with self._http.request(metodo, self.base_url + ruta, json=cuerpo,
                                      headers=headers) as r:
            texto = await r.text()
            try:
                datos = json.loads(texto) if texto.strip() else None
            except ValueError:
                datos = None
            return r.status, datos, texto

    async def _pedir_con_reintentos(self, clave: str, metodo: str, ruta: str,
                                    cuerpo: dict | None = None) -> dict:
        """Igual que _pedir, pero reintenta lo pasajero y traduce los errores."""
        ultimo = ""
        for intento in range(len(ESPERAS_REINTENTO) + 1):
            try:
                status, datos, texto = await self._pedir(clave, metodo, ruta, cuerpo)
            except (aiohttp.ClientError, TimeoutError) as e:
                status, datos, texto = 0, None, f"{type(e).__name__}: {e}"
            if status == 200 and isinstance(datos, dict):
                return datos
            if status == 401:
                raise ErrorDeepSeek("clave_invalida", "DeepSeek rechazó la clave (401)")
            if status == 402:
                raise ErrorDeepSeek("sin_saldo", "la cuenta de DeepSeek no tiene saldo (402)")
            ultimo = f"HTTP {status}: {texto[:300]}"
            if status not in REINTENTABLES and status != 0:
                break
            if intento < len(ESPERAS_REINTENTO):
                await asyncio.sleep(ESPERAS_REINTENTO[intento])
        raise ErrorDeepSeek("error", ultimo or "sin respuesta")

    async def chat(self, clave: str, cuerpo: dict) -> dict:
        """Un pedido a la API de chat, con reintentos. Lo usa también tools/reino/."""
        return await self._pedir_con_reintentos(clave, "POST", "/chat/completions", cuerpo)

    async def consultar_saldo(self, clave: str) -> tuple[str, float | None, str | None]:
        """(estado, saldo, moneda). estado: ok | sin_saldo | clave_invalida | error."""
        try:
            datos = await self._pedir_con_reintentos(clave, "GET", "/user/balance")
        except ErrorDeepSeek as e:
            return e.estado, None, None
        infos = datos.get("balance_infos") or []
        # Si hay saldo en dólares se usa ese; si no, el primero que haya.
        info = next((i for i in infos if i.get("currency") == "USD"),
                    infos[0] if infos else {})
        crudo = info.get("total_balance")
        try:
            saldo = float(crudo) if crudo is not None else None
        except (TypeError, ValueError):
            saldo = None
        if datos.get("is_available") is False:
            return "sin_saldo", saldo, info.get("currency")
        return "ok", saldo, info.get("currency")

    async def _buscar(self, clave: str, consulta: str) -> str:
        cuerpo = {"query": consulta, "count": core.RESULTADOS_POR_BUSQUEDA}
        datos = await self._pedir_con_reintentos(clave, "POST", "/v1/tools/search", cuerpo)
        resultados = []
        for r in (datos.get("results") or [])[: core.RESULTADOS_POR_BUSQUEDA]:
            resumen = r.get("summary") or r.get("snippet") or ""
            resultados.append({"titulo": r.get("title"), "url": r.get("url"),
                               "fecha": r.get("date"), "resumen": str(resumen)[:600]})
        return json.dumps(resultados, ensure_ascii=False) if resultados else "Sin resultados."

    async def _leer(self, clave: str, url: str) -> str:
        datos = await self._pedir_con_reintentos(clave, "POST", "/v1/tools/fetch",
                                                 {"url": url})
        contenido = str(datos.get("content") or "")
        if len(contenido) > core.MAX_CARACTERES_PAGINA:
            contenido = contenido[: core.MAX_CARACTERES_PAGINA] + "\n[... recortado]"
        return f"{datos.get('title') or ''}\n\n{contenido}".strip() or "La página vino vacía."

    async def decidir(self, clave: str, variante: str, sistema: str, mensaje: str,
                      herramientas: list[dict]) -> Resultado:
        """La conversación del día. Nunca levanta: todo termina en un Resultado."""
        t0 = time.monotonic()
        res = Resultado(estado="error")
        mensajes: list[dict] = [{"role": "system", "content": sistema},
                                {"role": "user", "content": mensaje}]
        con_internet = variante in core.CON_INTERNET
        try:
            for ronda in range(1, core.MAX_RONDAS + 1):
                res.rondas = ronda
                datos = await self._pedir_con_reintentos(clave, "POST", "/chat/completions", {
                    "model": core.MODELO,
                    "messages": mensajes,
                    "tools": herramientas,
                    "max_tokens": core.MAX_TOKENS,
                })
                self._sumar_uso(res, datos.get("usage") or {})
                res.modelo = datos.get("model") or res.modelo
                msg = ((datos.get("choices") or [{}])[0]).get("message") or {}
                if msg.get("reasoning_content"):
                    res.razonamiento = str(msg["reasoning_content"])[-4000:]

                # El mensaje del asistente vuelve completo, razonamiento incluido:
                # sin eso la API contesta 400 en la ronda siguiente.
                asistente = {"role": "assistant", "content": msg.get("content") or ""}
                if msg.get("reasoning_content"):
                    asistente["reasoning_content"] = msg["reasoning_content"]
                if msg.get("tool_calls"):
                    asistente["tool_calls"] = msg["tool_calls"]
                mensajes.append(asistente)

                # Si esta ronda cruzó el tope, de lo que pidió solo se atiende la
                # decisión: ya está pagada, y tirarla era pagar otra conversación
                # entera para reemplazarla. Búsquedas y lecturas no, que costarían más.
                llamadas = msg.get("tool_calls") or []
                sobre_tope = res.costo_usd > core.TOPE_POR_DECISION_USD
                for llamada in llamadas:
                    nombre = (llamada.get("function") or {}).get("name")
                    if sobre_tope and nombre != "registrar_decision":
                        continue
                    salida, final = await self._atender(clave, llamada, con_internet,
                                                         res, variante)
                    if final is not None:
                        res.decision = final
                        res.estado = "ok"
                        return res
                    mensajes.append({"role": "tool", "tool_call_id": llamada.get("id"),
                                     "content": salida})

                if res.costo_usd > core.TOPE_POR_DECISION_USD:
                    res.estado = "tope_por_decision"
                    res.error = (f"la decisión ya costó ${res.costo_usd:.3f}, más que el tope "
                                 f"de ${core.TOPE_POR_DECISION_USD:.2f}")
                    return res
                if not llamadas:
                    mensajes.append({"role": "user", "content": (
                        "Falta registrar la decisión: llamá a registrar_decision con los "
                        "siete activos.")})

            res.estado = "respuesta_invalida"
            res.error = f"no registró una decisión válida en {core.MAX_RONDAS} rondas"
            return res
        except ErrorDeepSeek as e:
            res.estado, res.error = e.estado, str(e)
            return res
        except Exception as e:
            # Cualquier otra cosa (un JSON con forma inesperada, un bug acá) no
            # puede tumbar el loop: queda registrada y se reintenta en la vuelta
            # siguiente, hasta el máximo de intentos del día.
            log.error("Error inesperado decidiendo %s: %s", variante, e, exc_info=True)
            res.estado, res.error = "error", f"{type(e).__name__}: {e}"
            return res
        finally:
            res.duracion_s = time.monotonic() - t0

    async def _atender(self, clave: str, llamada: dict, con_internet: bool,
                       res: Resultado, variante: str = ""
                       ) -> tuple[str, core.Decision | None]:
        """Ejecuta una herramienta. Devuelve (texto para el modelo, decisión final)."""
        f = llamada.get("function") or {}
        nombre = f.get("name")
        try:
            args = json.loads(f.get("arguments") or "{}")
        except ValueError:
            args = None
        if not isinstance(args, dict):
            return "ERROR: los argumentos no son un objeto JSON válido. Volvé a intentarlo.", None

        if nombre == "registrar_decision":
            decision, error = core.validar_decision(
                args, cortos=variante in core.CON_CORTOS, tope=core.tope_de(variante))
            if decision is None:
                return f"ERROR: {error}. Corregilo y volvé a llamar a registrar_decision.", None
            return "OK", decision

        if not con_internet or nombre not in ("buscar_en_internet", "leer_pagina"):
            return f"ERROR: la herramienta {nombre!r} no está disponible.", None

        tipo = "busqueda" if nombre == "buscar_en_internet" else "lectura"
        texto = str(args.get("consulta" if tipo == "busqueda" else "url") or "").strip()
        if not texto:
            return "ERROR: falta qué buscar o qué leer.", None
        try:
            salida = await (self._buscar(clave, texto) if tipo == "busqueda"
                            else self._leer(clave, texto))
            ok = True
        except ErrorDeepSeek as e:
            if e.estado != "error":
                raise                  # sin saldo o clave rota: no tiene sentido seguir
            salida, ok = f"ERROR: no se pudo ({e}). Seguí con lo que tengas.", False
        res.consultas.append({"tipo": tipo, "texto": texto[:500], "ok": ok})
        # Cada búsqueda o lectura exitosa se cobra aparte, por pedido.
        if ok:
            clave_precio = "busqueda_por_mil" if tipo == "busqueda" else "lectura_por_mil"
            res.costo_usd += float(self.precios.get(clave_precio, 0.0)) / 1000
        return salida, None

    def _sumar_uso(self, res: Resultado, uso: dict) -> None:
        res.tokens_entrada += int(uso.get("prompt_tokens") or 0)
        res.tokens_cache += int(uso.get("prompt_cache_hit_tokens") or 0)
        res.tokens_salida += int(uso.get("completion_tokens") or 0)
        res.costo_usd += core.costo_tokens(uso, self.precios,
                                           core.es_hora_pico(datetime.now(UTC)))
