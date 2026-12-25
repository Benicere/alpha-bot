"""
El servidor local del chat de la maqueta.

Existe por la clave: si la página llamara a DeepSeek directo, la clave tendría que
vivir en un HTML, que se copia y se manda por cualquier lado. Así queda en el .env
y la página solo habla con este proceso, que escucha únicamente en 127.0.0.1.

Sirve también la página, en vez de permitirle entrar desde file://: abrirle la
puerta al origen "null" se la abriría a cualquier sitio de internet con un iframe
aislado, que podría gastar la cuenta o leer el proyecto. Con la página en el mismo
origen no hace falta abrir nada, y se rechaza todo lo que venga de otro lado.

La cuenta de DeepSeek es la misma que paga el experimento EXP-04. De ahí los dos
frenos: un tope mensual propio y un piso de saldo por debajo del cual el chat se
apaga solo, para que preguntar nunca deje al experimento sin plata.

Uso (o doble clic en scripts/abrir_reino.bat):
  .venv/Scripts/python.exe -m tools.reino.servidor
"""

from __future__ import annotations

import asyncio
import json
import logging
import sys
from collections.abc import Callable
from datetime import UTC, datetime
from pathlib import Path

from aiohttp import web

from src.config import PROJECT_ROOT, load_config
from src.llm_trader.cerebro import Cerebro, leer_clave
from tools.reino.consejero import MAX_PREGUNTA, contestar
from tools.reino.corpus import Corpus, cargar

log = logging.getLogger("alpha_bot.reino")

HOST = "127.0.0.1"
PUERTO = 8377
HTML = Path.home() / "Desktop" / "alpha-bot-reino.html"
LIBRO = PROJECT_ROOT / "logs" / "reino_chat.jsonl"   # solo costos: ni preguntas ni respuestas
TOPE_MENSUAL_USD = 1.0
# El experimento gastó ~$0,02 por día: 180 días son ~$3,60. Compartido con el revisor de
# condiciones (tools/ops/revisar_condiciones.py): config/infra.yaml > deepseek.
PISO_SALDO_USD = float(load_config()["deepseek"]["piso_saldo_usd"])
TAMANO_MAXIMO = 256 * 1024

MOTIVOS = {
    "sin_clave": "Falta DEEPSEEK_API_KEY en el .env de esta PC.",
    "tope_mensual": f"El chat llegó a su tope de US$ {TOPE_MENSUAL_USD:.2f} este mes.",
    "piso_saldo": f"El saldo de DeepSeek bajó de US$ {PISO_SALDO_USD:.2f}. El chat se frena para "
                  "no dejar sin plata al experimento.",
    "clave_invalida": "DeepSeek rechazó la clave.",
    "sin_saldo": "La cuenta de DeepSeek no tiene saldo.",
    "error": "DeepSeek no contesta. Probá de nuevo en unos minutos.",
}


def gasto_del_mes(libro: Path, ahora: datetime) -> float:
    """Lo que gastó el chat en el mes calendario UTC, según su propio libro."""
    mes = ahora.strftime("%Y-%m")
    total = 0.0
    try:
        filas = libro.read_text(encoding="utf-8").splitlines()
    except OSError:
        return 0.0
    for fila in filas:
        try:
            dato = json.loads(fila)
            if str(dato["ts"]).startswith(mes):
                total += float(dato["costo_usd"])
        except (ValueError, KeyError, TypeError):
            continue
    return total


def anotar(libro: Path, ahora: datetime, res) -> None:
    libro.parent.mkdir(parents=True, exist_ok=True)
    with libro.open("a", encoding="utf-8") as f:
        f.write(json.dumps({"ts": ahora.isoformat(timespec="seconds"), "estado": res.estado,
                            "costo_usd": round(res.costo_usd, 6), "rondas": res.rondas,
                            "entrada": res.tokens_entrada, "cache": res.tokens_cache,
                            "salida": res.tokens_salida}) + "\n")


@web.middleware
async def guardia(request: web.Request, handler):
    """
    Host: frena el DNS rebinding (un dominio ajeno que apunta a 127.0.0.1).
    Origin y Content-Type: frenan a una página cualquiera mandando un POST a ciegas.
    """
    nombre = request.headers.get("Host", "").rsplit(":", 1)[0]
    if nombre not in (HOST, "localhost"):
        return web.json_response({"error": "host no permitido"}, status=403)
    if request.method == "POST":
        if request.headers.get("Origin") != f"http://{request.headers['Host']}":
            return web.json_response({"error": "origen no permitido"}, status=403)
        if request.content_type != "application/json":
            return web.json_response({"error": "se espera JSON"}, status=415)
    return await handler(request)


def crear_app(cerebro: Cerebro, corpus: Corpus, html: Path = HTML, libro: Path = LIBRO,
              clave_de: Callable[[], str | None] = leer_clave) -> web.Application:
    ocupado = asyncio.Lock()

    async def revisar() -> tuple[str | None, float | None, float]:
        """(por qué no se puede preguntar o None, saldo, gastado este mes). No gasta nada."""
        mes = gasto_del_mes(libro, datetime.now(UTC))
        clave = clave_de()
        if not clave:
            return "sin_clave", None, mes
        if mes >= TOPE_MENSUAL_USD:
            return "tope_mensual", None, mes
        estado, saldo, _ = await cerebro.consultar_saldo(clave)
        if estado != "ok":
            return estado, saldo, mes
        if saldo is None or saldo < PISO_SALDO_USD:
            return "piso_saldo", saldo, mes
        return None, saldo, mes

    async def inicio(_: web.Request) -> web.StreamResponse:
        if not html.exists():
            return web.Response(status=404, text=f"No encuentro la maqueta en {html}")
        return web.FileResponse(html, headers={"Cache-Control": "no-store",
                                               "X-Frame-Options": "DENY"})

    async def vivo(_: web.Request) -> web.Response:
        return web.json_response({"ok": True})

    async def estado(_: web.Request) -> web.Response:
        motivo, saldo, mes = await revisar()
        return web.json_response({
            "ok": motivo is None, "motivo": MOTIVOS.get(motivo or "", motivo), "saldo": saldo,
            "mes": round(mes, 4), "tope": TOPE_MENSUAL_USD, "piso": PISO_SALDO_USD})

    async def preguntar(request: web.Request) -> web.StreamResponse:
        try:
            cuerpo = await request.json()
        except ValueError:
            return web.json_response({"error": "JSON inválido"}, status=400)
        pregunta = str(cuerpo.get("pregunta") or "").strip() if isinstance(cuerpo, dict) else ""
        if not pregunta or len(pregunta) > MAX_PREGUNTA:
            return web.json_response({"error": "pregunta vacía o demasiado larga"}, status=400)
        if ocupado.locked():
            return web.json_response({"error": "ya hay una pregunta en curso"}, status=409)

        async with ocupado:
            resp = web.StreamResponse(headers={"Content-Type": "application/x-ndjson",
                                               "Cache-Control": "no-store"})
            await resp.prepare(request)

            async def emitir(evento: dict) -> None:
                await resp.write((json.dumps(evento, ensure_ascii=False) + "\n").encode())

            async def avisar(tipo: str, detalle: str) -> None:
                await emitir({"e": tipo, "t": detalle})

            motivo, saldo, mes = await revisar()
            if motivo:
                await emitir({"e": "error", "t": MOTIVOS.get(motivo, motivo)})
                return resp
            clave = clave_de() or ""
            historial = cuerpo.get("historial")
            mundo = cuerpo.get("mundo")
            res = await contestar(cerebro, clave, pregunta,
                                  historial if isinstance(historial, list) else [],
                                  mundo if isinstance(mundo, dict) else {}, corpus, avisar)
            # Se anota aunque haya fallado: lo gastado, gastado está.
            anotar(libro, datetime.now(UTC), res)
            mes += res.costo_usd
            if res.estado != "ok":
                await emitir({"e": "error", "t": MOTIVOS.get(res.estado) or MOTIVOS["error"],
                              "costo": res.costo_usd, "mes": round(mes, 4)})
                return resp
            await emitir({"e": "fin", "respuesta": res.respuesta, "historia": res.historia,
                          "titulo": res.titulo, "momentos": res.momentos, "fuentes": res.fuentes,
                          "costo": res.costo_usd, "mes": round(mes, 4), "saldo": saldo,
                          "tope": TOPE_MENSUAL_USD})
            return resp

    async def al_arrancar(_: web.Application) -> None:
        await cerebro.init()

    async def al_cerrar(_: web.Application) -> None:
        await cerebro.close()

    app = web.Application(middlewares=[guardia], client_max_size=TAMANO_MAXIMO)
    app.router.add_get("/", inicio)
    app.router.add_get("/api/vivo", vivo)
    app.router.add_get("/api/estado", estado)
    app.router.add_post("/api/preguntar", preguntar)
    app.on_startup.append(al_arrancar)
    app.on_cleanup.append(al_cerrar)
    return app


def main() -> int:
    if hasattr(sys.stdout, "reconfigure"):
        sys.stdout.reconfigure(errors="replace")
    logging.basicConfig(level=logging.WARNING, format="%(asctime)s %(levelname)s %(message)s")
    corpus = cargar(PROJECT_ROOT)
    print(f"Leídos {len(corpus.lineas)} archivos del proyecto.")
    print(f"El reino está en http://{HOST}:{PUERTO}/  (cerrá esta ventana para apagarlo)")
    precios = load_config().get("deepseek", {}).get("precios", {})
    try:
        web.run_app(crear_app(Cerebro(precios), corpus), host=HOST, port=PUERTO,
                    print=None, access_log=None)
    except OSError:
        print(f"El puerto {PUERTO} está ocupado: el servidor ya debe estar corriendo. "
              f"Entrá a http://{HOST}:{PUERTO}/")
        return 1
    return 0


if __name__ == "__main__":
    sys.exit(main())
