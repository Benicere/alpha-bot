"""
Trader DeepSeek — lo que se le dice al modelo (puro: arma textos y esquemas).

Las carteras 1 y 2 reciben EXACTAMENTE el mismo mensaje y las mismas reglas. La
única diferencia es la que se quiere medir: la 1 tiene herramientas para buscar
y leer en internet, la 2 no. Si alguien toca una sola de las dos consignas, la
comparación deja de medir las noticias y pasa a medir la redacción.

La cartera 5 (EXP-05) recibe lo mismo que la 1 salvo la regla de los cortos y la
descripción del peso en la herramienta. Se agregó sin cambiar una coma de lo que
reciben la 1 y la 2: tests/test_llm_cortos.py guarda una huella de esos textos y
falla si cambian.

La cartera 6 (EXP-06) recibe lo de la 5 con la regla del apalancamiento en lugar
de la de los cortos, y una línea diaria con su margen. Tampoco cambió nada de lo
que reciben la 1, la 2 y la 5 (tests/test_llm_apalancado.py).
"""

from __future__ import annotations

import copy
from datetime import datetime
from typing import Any

from src.llm_trader import core

HERRAMIENTA_DECISION = {
    "type": "function",
    "function": {
        "name": "registrar_decision",
        "description": ("Registra tu decisión del día. Llamala una sola vez, al final, "
                        "con los siete activos."),
        "parameters": {
            "type": "object",
            "properties": {
                "resumen": {
                    "type": "string",
                    "description": "Tu lectura del mercado hoy, en 2 a 4 oraciones.",
                },
                "activos": {
                    "type": "array",
                    "description": ("Exactamente un elemento por activo: "
                                    + ", ".join(core.CLAVES) + "."),
                    "items": {
                        "type": "object",
                        "properties": {
                            "activo": {"type": "string", "enum": list(core.CLAVES)},
                            "peso_objetivo": {
                                "type": "number",
                                "description": ("Fracción del capital total para este "
                                                "activo, entre 0 y 1. La suma de los "
                                                "siete no puede pasar de 1."),
                            },
                            "prob_sube_manana": {
                                "type": "number",
                                "description": ("Probabilidad, entre 0 y 1, de que el "
                                                "próximo cierre sea más alto que el de "
                                                "hoy. 0,5 significa 'no sé'."),
                            },
                            "horizonte": {"type": "string", "enum": list(core.HORIZONTES)},
                            "tesis": {
                                "type": "string",
                                "description": "Por qué este peso, en una o dos oraciones.",
                            },
                            "cambiaria_si": {
                                "type": "string",
                                "description": "Qué tendría que pasar para que cambies de idea.",
                            },
                        },
                        "required": ["activo", "peso_objetivo", "prob_sube_manana",
                                     "horizonte", "tesis", "cambiaria_si"],
                    },
                },
            },
            "required": ["resumen", "activos"],
        },
    },
}

HERRAMIENTAS_INTERNET = [
    {
        "type": "function",
        "function": {
            "name": "buscar_en_internet",
            "description": ("Busca en internet y devuelve los resultados más relevantes "
                            "(título, dirección, fecha y resumen). Sirve para noticias, "
                            "datos económicos, decisiones de bancos centrales, etc."),
            "parameters": {
                "type": "object",
                "properties": {
                    "consulta": {"type": "string",
                                 "description": "Qué buscar. Conviene incluir la fecha."},
                },
                "required": ["consulta"],
            },
        },
    },
    {
        "type": "function",
        "function": {
            "name": "leer_pagina",
            "description": "Lee el texto de una página web a partir de su dirección.",
            "parameters": {
                "type": "object",
                "properties": {"url": {"type": "string"}},
                "required": ["url"],
            },
        },
    },
]


def _herramienta_decision_con_cortos() -> dict:
    """La misma herramienta de decisión, con el peso que puede ser negativo."""
    h: dict[str, Any] = copy.deepcopy(HERRAMIENTA_DECISION)
    item = h["function"]["parameters"]["properties"]["activos"]["items"]
    item["properties"]["peso_objetivo"]["description"] = (
        "Fracción del capital total para este activo, entre -1 y 1. Positivo = "
        "comprado; negativo = vendido en corto (ganás si baja, perdés si sube). La "
        "suma de los siete en valor absoluto no puede pasar de 1.")
    return h


HERRAMIENTA_DECISION_CORTOS = _herramienta_decision_con_cortos()


def _herramienta_decision_apalancada() -> dict:
    """La de la 5, con el peso que puede pasar de 1 (cartera 6)."""
    h: dict[str, Any] = copy.deepcopy(HERRAMIENTA_DECISION)
    item = h["function"]["parameters"]["properties"]["activos"]["items"]
    tope = f"{core.APALANCAMIENTO_MAXIMO:g}"
    item["properties"]["peso_objetivo"]["description"] = (
        f"Fracción del capital total para este activo, entre -{tope} y {tope}. Positivo = "
        "comprado; negativo = vendido en corto (ganás si baja, perdés si sube). La "
        f"suma de los siete en valor absoluto no puede pasar de {tope}; lo que pase de 1 "
        "es plata prestada.")
    return h


HERRAMIENTA_DECISION_APALANCADA = _herramienta_decision_apalancada()


def herramientas(variante: str) -> list[dict]:
    if variante in core.CON_APALANCAMIENTO:
        decision = HERRAMIENTA_DECISION_APALANCADA
    elif variante in core.CON_CORTOS:
        decision = HERRAMIENTA_DECISION_CORTOS
    else:
        decision = HERRAMIENTA_DECISION
    if variante in core.CON_INTERNET:
        return [*HERRAMIENTAS_INTERNET, decision]
    return [decision]


def _tasa(clave: str) -> str:
    """El costo por lado de un activo como lo lee una persona: '0,12%'."""
    return f"{core.costo_por_lado(clave) * 100:.2f}".replace(".", ",") + "%"


_REGLA_SOLO_COMPRADO = (
    "- Solo comprado o en efectivo: un peso entre 0 y 1 por activo, y la suma no "
    "puede pasar de 1. No hay apalancamiento ni ventas en corto. Lo que no asignes "
    "queda en efectivo, que no rinde nada.",
)

# Lo que se le explica de más a la cartera 5. Dice las dos caras del corto a
# propósito: un modelo que solo lee "podés ganar si baja" se olvida de que la
# pérdida no tiene techo.
_REGLA_CORTOS = (
    "- Podés estar comprado, vendido en corto o en efectivo: un peso entre -1 y 1 "
    "por activo. Positivo = comprado (ganás si sube). Negativo = vendido en corto "
    "(ganás si baja, perdés si sube, y esa pérdida no tiene techo).",
    "- La suma de los pesos en valor absoluto no puede pasar de 1: un corto de 30% "
    "ocupa tanto capital como una compra de 30%. No hay apalancamiento. Lo que no "
    "asignes queda en efectivo, que no rinde nada.",
    "- Abrir o cerrar un corto cuesta lo mismo que comprar o vender. Cortar no es "
    "obligatorio: usalo cuando creas de verdad que algo va a bajar.",
)


def _regla_apalancada() -> tuple[str, ...]:
    """
    Lo que se le explica de más a la cartera 6: la regla de la 5, más el
    apalancamiento con sus dos costos (el interés y la liquidación) en números.
    Los números salen de core, no van escritos: si cambian, cambia lo que lee.
    """
    tope = core.APALANCAMIENTO_MAXIMO
    return (
        f"- Podés estar comprado, vendido en corto o en efectivo: un peso entre -{tope:g} "
        f"y {tope:g} por activo. Positivo = comprado (ganás si sube). Negativo = vendido "
        "en corto (ganás si baja, perdés si sube, y esa pérdida no tiene techo).",
        "- Podés usar apalancamiento: la suma de los pesos en valor absoluto puede llegar "
        f"hasta {tope:g} ({tope:.0%} de tu capital). Un corto de 30% ocupa tanto como una "
        "compra de 30%. Hasta 1 usás tu plata; lo que pase de 1 es prestado y paga "
        f"{core.TASA_PRESTAMO_ANUAL:.0%} anual, que se descuenta hora por hora. Lo "
        "que no asignes queda en efectivo, que no rinde nada.",
        "- Si tu capital cae por debajo del "
        f"{core.MARGEN_MANTENIMIENTO:.0%} de lo que tenés expuesto, te liquidan: se "
        "cierra todo al precio de ese momento (los ETFs, si Wall Street está cerrado, en "
        "la apertura siguiente) y quedás en efectivo hasta tu decisión siguiente. Con "
        f"{tope:g} veces, alcanza con que la cartera entera se mueva "
        f"{core.caida_que_liquida(tope):.0%} en contra; con 2 veces, "
        f"{core.caida_que_liquida(2.0):.0%}. El precio se vigila segundo a segundo.",
        "- Abrir o cerrar un corto cuesta lo mismo que comprar o vender. El apalancamiento "
        "multiplica las ganancias y las pérdidas por igual. Ni cortar ni apalancarse son "
        "obligatorios: usalos cuando creas de verdad que tenés razón.",
    )


def instrucciones(variante: str, ahora: datetime, inicial: float) -> str:
    """
    El mensaje de sistema. Comparte todo salvo el párrafo sobre internet.

    El capital y los costos salen de donde viven y no van escritos: si cambian, el
    modelo tiene que enterarse con el número verdadero, no con uno viejo.
    """
    fecha = ahora.astimezone(core.NUEVA_YORK).strftime("%d/%m/%Y %H:%M")
    cripto = next(a.clave for a in core.ACTIVOS if a.tipo == "cripto")
    etf = next(a.clave for a in core.ACTIVOS if a.tipo == "etf")
    capital = f"{inicial:,.0f}".replace(",", ".")       # 1.000, como se escribe acá
    lineas = [
        "Sos un trader que administra una cartera de prueba (paper trading) que arrancó "
        f"con {capital} dólares. Una vez por día decidís cuánto tener de cada uno de estos "
        "siete activos:",
        "",
        *(f"- {a.clave}: {a.descripcion}" for a in core.ACTIVOS),
        "",
        "Reglas:",
        *(_regla_apalancada() if variante in core.CON_APALANCAMIENTO
          else _REGLA_CORTOS if variante in core.CON_CORTOS else _REGLA_SOLO_COMPRADO),
        "- Las órdenes de BTC y ETH se ejecutan apenas decidís. Las de los ETFs, en la "
        "apertura del próximo día hábil de Wall Street.",
        f"- Cada cambio cuesta: {_tasa(cripto)} por lado en cripto y {_tasa(etf)} en ETFs. "
        "Mover la cartera todos los días sin un motivo se come el resultado.",
        "- Tu horizonte es de días a meses. Si tu visión no cambió, no hace falta "
        "cambiar nada: repetir los pesos actuales es una decisión válida.",
        "- Para cada activo das también la probabilidad de que mañana cierre más arriba "
        "que hoy (en cripto: dentro de 24 horas más arriba que ahora). Se va a medir qué "
        "tan calibrada es. 0,5 significa 'no sé', y está bien usarlo.",
        "",
    ]
    if variante in core.CON_INTERNET:
        lineas += [
            f"Tenés internet: buscar_en_internet y leer_pagina. Hoy es {fecha} en Nueva "
            "York. Antes de decidir, buscá las noticias y el contexto recientes que "
            "importen para estos activos: datos económicos, tasas y bancos centrales, "
            "geopolítica, petróleo, regulación y flujos de cripto, lo que juzgues "
            "relevante. Lo que sepas por tu entrenamiento puede estar desactualizado: si "
            "algo importa, verificalo. Tenés hasta "
            f"{core.MAX_RONDAS - 2} rondas de herramientas; usalas con criterio.",
        ]
    else:
        lineas += [
            f"Hoy es {fecha} en Nueva York. No tenés acceso a noticias ni a internet: "
            "decidí solo con los precios que te paso. No inventes noticias ni eventos; lo "
            "que sepas por tu entrenamiento está desactualizado.",
        ]
    lineas += [
        "",
        "Para terminar, llamá a la herramienta registrar_decision con los siete activos. "
        "Escribí todo en español.",
    ]
    return "\n".join(lineas)


# A mano y no con %A: el nombre del día saldría en el idioma del sistema, y el VPS
# está en inglés.
_DIAS = ("lunes", "martes", "miércoles", "jueves", "viernes", "sábado", "domingo")


def _pct(x: float | None, decimales: int = 1) -> str:
    return "s/d" if x is None else f"{x * 100:+.{decimales}f}%"


def _linea_margen(m: dict) -> list[str]:
    """
    Lo que ve la cartera 6 de su margen: cuánto está expuesta, cuánto debe y qué
    tan lejos está de que la liquiden. Y si la liquidaron desde la última
    decisión, se lo dice: sin eso vería "efectivo 100%" y no sabría por qué.
    """
    tasa = f"{core.TASA_PRESTAMO_ANUAL:.0%}"
    corte = f"{core.MARGEN_MANTENIMIENTO:.0%}"
    if m["bruta"] > 0:
        L = [f"  Exposición {m['apalancamiento']:.2f} veces tu capital · plata prestada "
             f"${m['deuda']:,.2f} (paga {tasa} anual) · margen {m['nivel']:.0%} (te "
             f"liquidan por debajo de {corte}) · intereses pagados hasta hoy "
             f"${m['intereses']:,.2f}."]
    else:
        L = [f"  Sin exposición: no debés nada. Intereses pagados hasta hoy "
             f"${m['intereses']:,.2f}."]
    if m.get("liquidado"):
        L.append(f"  ⚠️ TE LIQUIDARON el {m['liquidado']}: tu capital cayó debajo del {corte} "
                 "de lo expuesto y se cerró todo. Lo que ves es lo que quedó.")
    return L


def mensaje_del_dia(ahora: datetime, dia_numero: int, mercado: dict[str, dict],
                    cartera: dict, diario: list[dict], wall_street_abierto: bool,
                    margen: dict | None = None) -> str:
    """
    El mensaje de cada día: la cartera, los precios y su propia memoria.

    `mercado[clave]` = {"indicadores": dict, "ultimos": [cierres...], "precio": float}
    `cartera` = {"equity", "efectivo", "inicial", "pesos": {clave: peso},
                 "pendientes": {clave: peso}}
    `diario` = [{"dia", "resumen", "pesos"}...] de la más vieja a la más nueva.
    `margen` = solo la cartera 6: {"bruta", "deuda", "nivel", "apalancamiento",
               "intereses", "liquidado": "dd/mm hh:mm" o None} (de core.Margen). Sin él, el mensaje es letra por
               letra el de siempre (lo atan las huellas de la 1, la 2 y la 5).
    """
    ny = ahora.astimezone(core.NUEVA_YORK)
    L = [f"Día {dia_numero} del experimento — {_DIAS[ny.weekday()]} {ny:%d/%m/%Y %H:%M} "
         f"en Nueva York. "
         f"Wall Street está {'ABIERTO' if wall_street_abierto else 'CERRADO'}.", ""]

    eq = cartera["equity"]
    L.append(f"TU CARTERA: capital ${eq:,.2f} ({(eq / cartera['inicial'] - 1) * 100:+.2f}% desde el "
             f"inicio), efectivo ${cartera['efectivo']:,.2f} "
             f"({cartera['efectivo'] / eq * 100 if eq else 0:.0f}%)"
             + (" — incluye lo que cobraste al vender en corto, que vas a tener que "
                "devolver al recomprar" if any(p < 0 for p in cartera["pesos"].values())
                else "") + ".")
    if margen is not None:
        L += _linea_margen(margen)
    for c in core.CLAVES:
        p = cartera["pesos"].get(c, 0.0)
        extra = ""
        if c in cartera.get("pendientes", {}):
            extra = (f" (orden pendiente para la próxima apertura: llevarlo a "
                     f"{cartera['pendientes'][c] * 100:.0f}%)")
        L.append(f"  {c}: {p * 100:.1f}%{extra}")
    L.append("")

    L.append("PRECIOS (cierres diarios; en cripto el último es el precio de ahora):")
    for a in core.ACTIVOS:
        m = mercado[a.clave]
        i = m["indicadores"]
        L.append(
            f"- {a.clave} ({a.nombre}) {m['precio']:,.2f} | 1d {_pct(i.get('ret_1d'))} "
            f"· 5d {_pct(i.get('ret_5d'))} · 20d {_pct(i.get('ret_20d'))} · 60d "
            f"{_pct(i.get('ret_60d'))} · 1 año {_pct(i.get('ret_1a'))} | vs media 50d "
            f"{_pct(i.get('vs_media_50'))} · vs media 200d {_pct(i.get('vs_media_200'))}"
            f" | volatilidad anual {_pct(i.get('vol_anual'), 0).lstrip('+')} | caída "
            f"máxima del año {_pct(i.get('caida_max_1a'), 0).lstrip('+')} | posición en "
            f"el rango del año "
            + ("s/d" if i.get("pos_rango_1a") is None else f"{i['pos_rango_1a'] * 100:.0f}%"))
        L.append("    últimos cierres: " + ", ".join(f"{x:,.2f}" for x in m["ultimos"]))
    L.append("")

    if diario:
        L.append("TUS ÚLTIMAS DECISIONES (tu memoria):")
        for d in diario:
            pesos = " · ".join(f"{c} {d['pesos'].get(c, 0) * 100:.0f}%" for c in core.CLAVES)
            L.append(f"- {d['dia']}: {pesos}")
            L.append(f"  {d['resumen']}")
    else:
        L.append("Es tu primera decisión: todavía no tenés historial.")
    return "\n".join(L)
