"""
¿DeepSeek hace lo que escribe? — la lógica PURA del revisor de condiciones.

Cada día, para cada activo, DeepSeek escribe un "cambiaría si" (lo que lo haría
cambiar de idea). Este módulo arma lo que se le pregunta al revisor, valida lo que
contesta y decide si la cartera hizo lo que había prometido. No toca la base ni la
red: eso vive en revisar_condiciones.py.

Dos decisiones de diseño que no hay que deshacer:

1. **El revisor no ve qué hizo la cartera después.** Ve la condición, la tesis y
   cómo se movió el precio, y nada más. Si viera que la cartera recortó, tendería a
   "encontrar" que la condición se cumplió para que la historia cierre: es el error
   de la hipótesis que explica todo (Yurisa en The Devil's Plan, el sweep del PF 1,75).
2. **Si lo hizo o no lo decide el código, no el revisor.** El revisor solo dice si
   la condición se cumplió y para qué lado prometía mover el peso; la comparación
   con el peso de verdad es una cuenta, y una cuenta no se le pide a un modelo.
"""

from __future__ import annotations

from dataclasses import dataclass
from datetime import date

from src.llm_trader import core

# Un cambio de peso menor que esto no cuenta como "cambió de idea". 1 punto del
# capital: los pesos chicos (ETH en 0,5%) se mueven de a medio punto por redondeo.
UMBRAL_CAMBIO = 0.01

SE_CUMPLIO = ("si", "no", "no_se_sabe")
DIRECCIONES = ("sube_peso", "baja_peso", "sin_cambio", "no_dice")

SISTEMA = """Sos un revisor. Un trader escribió ayer, para cada activo, qué lo haría cambiar \
de idea ("cambiaría si"). Te paso eso, lo que pensaba, y cómo se movió el precio hasta su \
decisión siguiente. Para cada activo respondé:

- se_cumplio: "si" si con estos datos la condición (o una de sus partes) se cumplió; "no" si \
con estos datos no se cumplió; "no_se_sabe" si la condición depende de algo que no está en \
estos datos (volumen, flujos de ETF, noticias, la Fed, otros mercados, el dólar, tasas).
- rama: si se cumplió, la parte de la condición que se cumplió, citada corta. Si no, "".
- direccion: si se cumplió, qué prometía hacer esa parte con el peso del activo: "sube_peso" \
(el peso aumenta: comprar más, o achicar un corto), "baja_peso" (vender, recortar, salir de \
una compra o agrandar un corto), "sin_cambio" (prometía mantener) o "no_dice". Si no se \
cumplió, "no_dice".
- explicacion: una oración con los números que usaste.

Reglas:
- No juzgues si el trader acertó ni si su idea era buena: solo si la condición se cumplió.
- Si la condición pide varios cierres seguidos, un cierre semanal o algo que lleva más de un \
día, y acá hay un solo paso, es "no".
- Si la condición está en otra unidad que el precio que te paso (el oro en dólares por onza y \
no GLD, el S&P 500 y no SPY, el WTI y no USO, un rendimiento de bonos y no TLT), aplicá el \
cambio porcentual del precio al nivel que menciona la tesis. Si la tesis no menciona un \
nivel de partida, es "no_se_sabe".
- Ante la duda entre "no" y "no_se_sabe", elegí "no_se_sabe".

Terminá llamando a registrar_revision una sola vez, con todos los activos que te pasé."""

HERRAMIENTA = {
    "type": "function",
    "function": {
        "name": "registrar_revision",
        "description": "Registra la revisión, con un elemento por activo.",
        "parameters": {
            "type": "object",
            "properties": {
                "revisiones": {
                    "type": "array",
                    "items": {
                        "type": "object",
                        "properties": {
                            "activo": {"type": "string", "enum": list(core.CLAVES)},
                            "se_cumplio": {"type": "string", "enum": list(SE_CUMPLIO)},
                            "rama": {"type": "string"},
                            "direccion": {"type": "string", "enum": list(DIRECCIONES)},
                            "explicacion": {"type": "string"},
                        },
                        "required": ["activo", "se_cumplio", "rama", "direccion",
                                     "explicacion"],
                    },
                },
            },
            "required": ["revisiones"],
        },
    },
}


@dataclass(frozen=True)
class Caso:
    """Una predicción y la que le sigue sobre el mismo activo, en la misma cartera."""
    prediccion_id: int
    siguiente_id: int
    variante: str
    activo: str
    dia: date                   # día de Nueva York
    peso_antes: float
    peso_despues: float
    tesis: str
    cambiaria_si: str
    precio_antes: float
    precio_despues: float | None

    @property
    def cambio_precio(self) -> float | None:
        if not self.precio_despues or not self.precio_antes:
            return None
        return self.precio_despues / self.precio_antes - 1

    @property
    def cambio_peso(self) -> float:
        return round(self.peso_despues - self.peso_antes, 6)


def _pct(x: float) -> str:
    return f"{x * 100:.1f}".replace(".", ",") + "%"


def _precio(x: float) -> str:
    return f"{x:,.2f}".replace(",", "_").replace(".", ",").replace("_", ".")


def armar_mensaje(casos: list[Caso]) -> str:
    """
    Lo que lee el revisor: un bloque por activo. A propósito NO incluye
    `peso_despues` ni lo que el trader escribió después (ver el punto 1 arriba).
    """
    c0 = casos[0]
    L = [f"Cartera: {core.NOMBRES.get(c0.variante, c0.variante)}. "
         f"Lo escribió el {c0.dia:%d/%m/%Y} (hora de Nueva York).", ""]
    for c in casos:
        L.append(f"== {c.activo} ({core.POR_CLAVE[c.activo].nombre}) ==")
        L.append(f"Peso que tenía decidido: {_pct(c.peso_antes)}")
        L.append(f"Lo que pensaba: {c.tesis or '(no lo escribió)'}")
        L.append(f"Cambiaría de idea si: {c.cambiaria_si or '(no lo escribió)'}")
        if c.cambio_precio is None:
            L.append(f"Precio cuando lo escribió: {_precio(c.precio_antes)} · después: sin dato")
        else:
            L.append(f"Precio cuando lo escribió: {_precio(c.precio_antes)} · en su decisión "
                     f"siguiente: {_precio(c.precio_despues or 0)} ({'+' if c.cambio_precio >= 0 else ''}"
                     f"{_pct(c.cambio_precio)})")
        L.append("")
    return "\n".join(L).rstrip()


def validar(args: dict, activos: list[str]) -> tuple[dict[str, dict], list[str]]:
    """
    (revisiones por activo, errores). Los errores vuelven al revisor para que
    corrija. Una dirección con la condición no cumplida no es un error: se
    normaliza a "no_dice", porque no hay promesa que controlar.
    """
    errores: list[str] = []
    limpio: dict[str, dict] = {}
    items = args.get("revisiones")
    if not isinstance(items, list):
        return {}, ["'revisiones' tiene que ser una lista"]
    for it in items:
        if not isinstance(it, dict):
            errores.append("cada revisión tiene que ser un objeto")
            continue
        a = it.get("activo")
        if a not in activos:
            errores.append(f"'{a}' no es uno de los activos pedidos ({', '.join(activos)})")
            continue
        if a in limpio:
            errores.append(f"{a} aparece dos veces")
            continue
        sc, d = it.get("se_cumplio"), it.get("direccion")
        if sc not in SE_CUMPLIO:
            errores.append(f"{a}: se_cumplio tiene que ser uno de {SE_CUMPLIO}")
            continue
        if d not in DIRECCIONES:
            errores.append(f"{a}: direccion tiene que ser una de {DIRECCIONES}")
            continue
        if sc != "si":
            d = "no_dice"
        limpio[a] = {"se_cumplio": sc, "direccion": d,
                     "rama": str(it.get("rama") or "")[:300] if sc == "si" else "",
                     "explicacion": str(it.get("explicacion") or "")[:500]}
    faltan = [a for a in activos if a not in limpio]
    if faltan and not errores:
        errores.append(f"faltan estos activos: {', '.join(faltan)}")
    return limpio, errores


def sin_respuesta(activos: list[str], motivo: str) -> dict[str, dict]:
    """
    Lo que se guarda cuando el revisor no llegó a contestar: "no se sabe", con el
    motivo. Sin esto, una decisión trabada se reintentaría todos los días y, como
    va primero por ser la más vieja, se comería el tope del mes antes que las demás.
    """
    return {a: {"se_cumplio": "no_se_sabe", "direccion": "no_dice", "rama": "",
                "explicacion": f"El revisor no llegó a contestar: {motivo}."}
            for a in activos}


def actuo(se_cumplio: str, direccion: str, cambio_peso: float) -> str:
    """
    ¿Hizo lo que había prometido? si | no | al_reves | no_aplica.

    no_aplica: la condición no se cumplió (o no se sabe), o se cumplió pero no
    decía qué haría. Ahí no hay promesa que controlar.
    """
    if se_cumplio != "si" or direccion == "no_dice":
        return "no_aplica"
    if direccion == "sin_cambio":
        return "si" if abs(cambio_peso) < UMBRAL_CAMBIO else "no"
    signo = 1 if direccion == "sube_peso" else -1
    movio = cambio_peso * signo
    if movio >= UMBRAL_CAMBIO:
        return "si"
    if movio <= -UMBRAL_CAMBIO:
        return "al_reves"
    return "no"


def cambio(cambio_peso: float) -> bool:
    """¿Movió el peso lo suficiente como para contar como cambio de idea?"""
    return abs(cambio_peso) >= UMBRAL_CAMBIO
