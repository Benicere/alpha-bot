"""
La animación que DeepSeek le pide a la maqueta. Lógica pura, sin I/O.

La maqueta no ejecuta nada que venga de DeepSeek: recibe un guion en un vocabulario
cerrado (enviar, bloquear, decir, disparar) y lo traduce a las mismas funciones de
las historias. Por eso un archivo con instrucciones escondidas, en el peor caso,
hace pasear la cámara: no hay forma de que corra código ni de que toque al bot.
"""

from __future__ import annotations

from typing import Any

from src.llm_trader.core import CLAVES

TIPOS = ("dato", "aviso", "externo", "orden", "bloqueo")
MAX_MOMENTOS = 10
MAX_ACCIONES = 3
MAX_RESPUESTA = 1500
MAX_TEXTO = 320
MAX_ETIQUETA = 44
MAX_DICHO = 60

_ACCION = {
    "type": "object",
    "properties": {
        "accion": {"type": "string", "enum": ["enviar", "bloquear", "decir", "disparar"],
                   "description": "enviar: algo viaja de una pieza a otra. bloquear: sale pero "
                                  "no llega. decir: burbuja sobre una pieza. disparar: la "
                                  "catapulta ejecuta la orden de un activo."},
        "de": {"type": "string", "description": "enviar/bloquear: id de la pieza de origen"},
        "a": {"type": "string", "description": "enviar/bloquear: id de la pieza de destino"},
        "etiqueta": {"type": "string", "description": "enviar/bloquear: qué viaja, 2 a 5 palabras"},
        "tipo": {"type": "string", "enum": list(TIPOS),
                 "description": "dato azul, aviso verde, externo violeta, orden naranja, "
                                "bloqueo rojo"},
        "quien": {"type": "string", "description": "decir: id de la pieza que habla"},
        "texto": {"type": "string", "description": "decir: hasta 8 palabras"},
        "activo": {"type": "string", "enum": list(CLAVES), "description": "disparar: qué activo"},
    },
    "required": ["accion"],
}

HERRAMIENTAS: list[dict] = [
    {"type": "function", "function": {
        "name": "buscar",
        "description": "Busca en todos los archivos del proyecto (documentación, informes, "
                       "experimentos, código y configuración). Devuelve archivo, línea y un "
                       "extracto. Conviene usar palabras concretas, no frases.",
        "parameters": {"type": "object", "properties": {
            "consulta": {"type": "string"},
            "carpeta": {"type": "string",
                        "description": "Opcional: limita a una carpeta, como docs/ o src/"},
        }, "required": ["consulta"]},
    }},
    {"type": "function", "function": {
        "name": "leer",
        "description": "Lee líneas de un archivo del proyecto, numeradas.",
        "parameters": {"type": "object", "properties": {
            "archivo": {"type": "string", "description": "Ruta tal como figura en la lista"},
            "desde": {"type": "integer", "description": "Primera línea, desde 1"},
            "hasta": {"type": "integer", "description": "Última línea"},
        }, "required": ["archivo"]},
    }},
    {"type": "function", "function": {
        "name": "responder",
        "description": "Termina la conversación: entrega la respuesta y lo que hay que mostrar "
                       "en la maqueta.",
        "parameters": {"type": "object", "properties": {
            "respuesta": {"type": "string", "description": "Texto plano, sin markdown, corto"},
            "fuentes": {"type": "array", "items": {"type": "string"},
                        "description": "Rutas de los archivos en los que te basaste"},
            "historia": {"type": "integer",
                         "description": "Número de una historia ya armada, si cubre la pregunta"},
            "titulo": {"type": "string", "description": "Título de la animación, 2 a 6 palabras"},
            "momentos": {"type": "array", "items": {"type": "object", "properties": {
                "protagonista": {"type": "array", "items": {"type": "string"},
                                 "description": "Ids de pieza que la cámara encuadra: una sola "
                                                "para un primer plano"},
                "texto": {"type": "string", "description": "Qué pasa acá, una o dos frases"},
                "tipo": {"type": "string", "enum": list(TIPOS)},
                "acciones": {"type": "array", "items": _ACCION},
            }, "required": ["protagonista", "texto"]}},
        }, "required": ["respuesta"]},
    }},
]
SOLO_RESPONDER = [h for h in HERRAMIENTAS if h["function"]["name"] == "responder"]


def _texto(valor: Any, tope: int) -> str:
    return str(valor if valor is not None else "").strip()[:tope]


def _accion(a: Any, piezas: set[str]) -> tuple[dict | None, str | None]:
    if not isinstance(a, dict):
        return None, "una acción no es un objeto"
    nombre = a.get("accion")
    if nombre in ("enviar", "bloquear"):
        de, para = a.get("de"), a.get("a")
        if de not in piezas or para not in piezas:
            return None, f"{nombre}: {de!r} o {para!r} no es una pieza de la lista"
        if de == para:
            return None, f"{nombre}: el origen y el destino son la misma pieza"
        tipo = a.get("tipo") if a.get("tipo") in TIPOS else "dato"
        return {"accion": nombre, "de": de, "a": para, "tipo": tipo,
                "etiqueta": _texto(a.get("etiqueta"), MAX_ETIQUETA)}, None
    if nombre == "decir":
        if a.get("quien") not in piezas:
            return None, f"decir: {a.get('quien')!r} no es una pieza de la lista"
        return {"accion": "decir", "quien": a["quien"],
                "texto": _texto(a.get("texto"), MAX_DICHO)}, None
    if nombre == "disparar":
        if a.get("activo") not in CLAVES:
            return None, f"disparar: {a.get('activo')!r} no es uno de los activos"
        return {"accion": "disparar", "activo": a["activo"]}, None
    return None, f"la acción {nombre!r} no existe"


def _momento(m: Any, piezas: set[str]) -> tuple[dict | None, list[str]]:
    if not isinstance(m, dict):
        return None, ["un momento no es un objeto"]
    errores: list[str] = []
    crudos = m.get("protagonista")
    crudos = crudos if isinstance(crudos, list) else [crudos]
    protagonistas = [p for p in crudos if p in piezas][:6]
    if len(protagonistas) < len(crudos):
        errores.append(f"protagonista desconocido en {crudos!r}")
    texto = _texto(m.get("texto"), MAX_TEXTO)
    if not protagonistas or not texto:
        return None, errores or ["un momento no tiene protagonista o texto"]
    acciones = []
    for a in (m.get("acciones") or [])[:MAX_ACCIONES]:
        limpia, error = _accion(a, piezas)
        if limpia:
            acciones.append(limpia)
        if error:
            errores.append(error)
    tipo = m.get("tipo") if m.get("tipo") in TIPOS else "dato"
    return {"protagonista": protagonistas, "texto": texto, "tipo": tipo,
            "acciones": acciones}, errores


def validar(args: dict, piezas: set[str], n_historias: int) -> tuple[dict, list[str]]:
    """
    Devuelve (lo que se puede mostrar, los errores).

    Se queda con lo que está bien en vez de rechazar todo: si el modelo no logra
    corregirse, una respuesta con menos animación vale más que ninguna.
    """
    errores: list[str] = []
    respuesta = _texto(args.get("respuesta"), MAX_RESPUESTA)
    if not respuesta:
        errores.append("falta el texto de la respuesta")
    historia = args.get("historia")
    if isinstance(historia, bool) or not isinstance(historia, int) \
            or not 0 <= historia < n_historias:
        if historia is not None:
            errores.append(f"la historia {historia!r} no existe")
        historia = None
    crudos = args.get("momentos")
    crudos = crudos if isinstance(crudos, list) else []
    momentos = []
    for m in crudos[:MAX_MOMENTOS]:
        limpio, errs = _momento(m, piezas)
        errores.extend(errs)
        if limpio:
            momentos.append(limpio)
    if historia is not None:
        momentos = []
    fuentes = args.get("fuentes")
    return {"respuesta": respuesta, "historia": historia, "momentos": momentos,
            "titulo": _texto(args.get("titulo"), 70) or "Lo que preguntaste",
            "fuentes": [str(f) for f in fuentes] if isinstance(fuentes, list) else []}, errores
