"""
Trader DeepSeek — lógica PURA: no toca red, base ni logs (Mandamiento 4).

Los parámetros del experimento viven ACÁ y no en config/, por la misma razón que
los del trend (ARCHITECTURE.md > E1 y E3): son lo que se pre-registró en
reports/experimentos/04_trader_deepseek.md. Cambiar uno es correr OTRO
experimento, y eso tiene que quedar en un commit con su motivo, no en un YAML que
alguien toca un martes.

Lo operativo que sí puede cambiar sin cambiar el experimento —el tope de gasto y
los precios de DeepSeek— vive en config/.
"""

from __future__ import annotations

import math
import random
from dataclasses import dataclass, replace
from datetime import UTC, date, datetime, time, timedelta
from zoneinfo import ZoneInfo

from src.fees import ETF_COSTO, SLIPPAGE, SPOT_TAKER_FEE

NUEVA_YORK = ZoneInfo("America/New_York")


@dataclass(frozen=True)
class Activo:
    clave: str          # cómo lo nombran el modelo, la base y el tablero
    nombre: str
    tipo: str           # "cripto" (Binance spot, 24/7) | "etf" (Wall Street)
    fuente: str         # símbolo en su fuente: "BTC/USDT" en Binance, "SPY" en Yahoo
    descripcion: str


# Siete activos de cinco familias que se mueven poco juntas. Son ETFs y no
# índices porque un índice no se puede comprar: el paper tiene que operar algo
# que exista. Todos tienen décadas de liquidez, así que no hay sesgo de
# supervivencia que corregir: ninguno se va a deslistar mañana.
ACTIVOS: tuple[Activo, ...] = (
    Activo("BTC", "Bitcoin", "cripto", "BTC/USDT", "Bitcoin al contado (Binance)"),
    Activo("ETH", "Ethereum", "cripto", "ETH/USDT", "Ethereum al contado (Binance)"),
    Activo("SPY", "S&P 500", "etf", "SPY",
           "ETF del S&P 500: las 500 empresas más grandes de EE.UU."),
    Activo("QQQ", "Nasdaq 100", "etf", "QQQ",
           "ETF del Nasdaq 100: las tecnológicas grandes de EE.UU."),
    Activo("GLD", "Oro", "etf", "GLD", "ETF respaldado por oro físico"),
    Activo("TLT", "Bonos largos", "etf", "TLT",
           "ETF de bonos del Tesoro de EE.UU. a más de 20 años"),
    Activo("USO", "Petróleo", "etf", "USO", "ETF que sigue al petróleo WTI vía futuros"),
)
POR_CLAVE = {a.clave: a for a in ACTIVOS}
CLAVES = tuple(a.clave for a in ACTIVOS)

VARIANTES = ("deepseek_internet", "deepseek_precio", "comprar_y_esperar", "azar",
             "deepseek_cortos", "deepseek_apalancado")
VARIANTES_LLM = ("deepseek_internet", "deepseek_precio", "deepseek_cortos",
                 "deepseek_apalancado")
NOMBRES = {
    "deepseek_internet": "1 · DeepSeek con internet",
    "deepseek_precio": "2 · DeepSeek solo con precio",
    "comprar_y_esperar": "3 · Comprar y esperar",
    "azar": "4 · Al azar",
    "deepseek_cortos": "5 · DeepSeek con internet y cortos",
    "deepseek_apalancado": "6 · DeepSeek con cortos y apalancamiento",
}

# La cartera 5 (EXP-05, reports/experimentos/05_cartera_con_cortos.md) arrancó
# el 11/11/2026, nueve días después que las otras cuatro: es la 1 con permiso
# para vender en corto. Se compara contra la 1 desde el día en que arrancó la 5,
# no desde el 02/11. Las consignas de la 1 y la 2 no cambiaron ni una coma
# (lo ata tests/test_llm_cortos.py): EXP-04 sigue intacto.
#
# La cartera 6 (EXP-06, reports/experimentos/06_cartera_apalancada.md) se sumó
# el 16/11/2026: es la 5 con permiso para apalancarse. Tampoco cambió una coma
# de lo que reciben la 1, la 2 y la 5 (tests/test_llm_apalancado.py).
CON_INTERNET = ("deepseek_internet", "deepseek_cortos", "deepseek_apalancado")
CON_CORTOS = ("deepseek_cortos", "deepseek_apalancado")
CON_APALANCAMIENTO = ("deepseek_apalancado",)

# ── El apalancamiento de la cartera 6 (pre-registrado en EXP-06) ────────────
# Hasta 3 veces el capital, sumando compras y cortos en valor absoluto. Es el
# máximo de una cuenta con margen cruzado de Binance; para los ETFs, una cuenta
# común (Reg T) da 2x de un día para otro, y 3x pide "portfolio margin": está
# anotado como simplificación.
APALANCAMIENTO_MAXIMO = 3.0
# Si el capital cae por debajo del 25% de lo expuesto, se liquida todo. Es el
# mantenimiento mínimo de Reg T para posiciones compradas. Con 3x, alcanza con
# que la cartera entera se mueva ~11% en contra (ver caida_que_liquida).
MARGEN_MANTENIMIENTO = 0.25
# Lo que paga la plata prestada (todo lo expuesto por encima del capital), por
# año. Fijo y no de mercado, para que no dependa de otra fuente: en el medio del
# rango real de fines de 2026 (5-6% del margen de un broker de ETFs, 5-12% del
# préstamo en USDT o del funding de un perpetuo). Se cobra hora por hora.
TASA_PRESTAMO_ANUAL = 0.08
SEGUNDOS_POR_ANIO = 365 * 86400

# El modelo se nombra acá porque es parte de lo pre-registrado. Igual se anota en
# cada decisión el modelo que DeepSeek DICE haber usado: si lo cambian por detrás,
# el experimento se corta ahí (patrón de siempre: la herramienta asume una cosa y
# el sistema hace otra).
MODELO = "deepseek-flash"

# Media hora después del cierre de Wall Street, en hora de Nueva York (con su
# horario de verano incluido). El cierre ya es definitivo y las órdenes de ETFs
# salen en la apertura siguiente, así que nadie opera con un precio que no existía.
HORA_DECISION = time(16, 30)

# Un intento fallido (timeout, respuesta mal armada) se reintenta en la vuelta
# siguiente del loop, hasta tres por día. Más que eso es gastar plata en un
# problema que no se va a arreglar solo.
MAX_INTENTOS_POR_DIA = 3

# Límites de una decisión. Cada ronda reenvía la conversación entera, así que el
# costo crece con las búsquedas: diez rondas y $0,25 alcanzan de sobra para un
# análisis serio y cortan cualquier bucle antes de que vacíe la cuenta.
MAX_RONDAS = 10
MAX_TOKENS = 16384
TOPE_POR_DECISION_USD = 0.25
MAX_CARACTERES_PAGINA = 6000
RESULTADOS_POR_BUSQUEDA = 8

ORDEN_MINIMA_USD = 10.0      # por debajo no vale la comisión (mismo mínimo que Binance)
# Para la media de 200 y el año de máximos y mínimos. 400 y no 300: un año de
# cripto son 365 velas (opera todos los días), y con 300 el retorno anual de BTC
# y ETH salía "s/d" (visto en el ensayo general del 02/11/2026). A los ETFs les
# sobra: 400 sesiones son más de un año y medio.
DIAS_HISTORIA = 400
DIAS_DIARIO = 5              # cuántas decisiones propias ve el modelo como memoria

# Las órdenes de ETFs se ejecutan al precio de apertura, pero recién quince
# minutos después: el dato de apertura de Yahoo tarda en quedar firme.
MARGEN_APERTURA = timedelta(minutes=15)
CIERRE_FIRME = time(16, 15)

HORIZONTES = ("dias", "semanas", "meses")


def costo_por_lado(clave: str) -> float:
    """Lo que cuesta mover un dólar de este activo, en un sentido."""
    if POR_CLAVE[clave].tipo == "cripto":
        return SPOT_TAKER_FEE + SLIPPAGE
    return ETF_COSTO


def faltantes(precios: dict[str, float]) -> list[str]:
    """
    Los activos sin precio. Con uno solo que falte no se sabe cuánto vale la
    cartera: no se decide, no se opera, no se fotografía ni se informa un capital
    (F1-E del trend). Vive acá para que los cinco lugares que lo preguntan usen
    la misma vara.
    """
    return [c for c in CLAVES if c not in precios]


def tope_de(variante: str) -> float:
    """Cuántas veces el capital puede tener expuesto una cartera (1 = sin apalancamiento)."""
    return APALANCAMIENTO_MAXIMO if variante in CON_APALANCAMIENTO else 1.0


# ── El margen (cartera 6) ───────────────────────────────────────────────────

@dataclass(frozen=True)
class Margen:
    equity: float        # efectivo + tenencias a precio de ahora
    bruta: float         # exposición bruta: compras y cortos en valor absoluto
    deuda: float         # lo expuesto por encima del capital: plata prestada

    @property
    def apalancamiento(self) -> float:
        """Exposición sobre capital: 2,4 = expuesto 2,4 veces lo que tiene."""
        return self.bruta / self.equity if self.equity > 0 else math.inf

    @property
    def nivel(self) -> float:
        """Capital sobre exposición. Debajo de MARGEN_MANTENIMIENTO, se liquida."""
        return self.equity / self.bruta if self.bruta > 0 else math.inf


def margen(efectivo: float, tenencias: dict[str, float], precios: dict[str, float]) -> Margen:
    """
    El estado del margen. La deuda es todo lo expuesto por encima del capital,
    cuente o no como "efectivo negativo" en la cuenta: un corto de 30% ocupa
    tanto como una compra de 30% (la regla de la 5), así que con 100% comprado y
    100% corto sobre $1.000 se deben $1.000, aunque la venta en corto haya
    dejado el efectivo en cero.
    """
    equity = efectivo + sum(q * precios.get(a, 0.0) for a, q in tenencias.items())
    bruta = sum(abs(q * precios.get(a, 0.0)) for a, q in tenencias.items())
    return Margen(equity, bruta, max(0.0, bruta - max(equity, 0.0)))


def achica(actual: float, nuevo: float) -> bool:
    """
    ¿Pasar de `actual` a `nuevo` (pesos o dólares, con signo) reduce la posición
    sin darla vuelta? Achicar se permite siempre, aun pasada del tope o debajo
    del margen: cerrar no se le niega a nadie. La usan la baranda de la 6 y el
    orden de sus órdenes, que tienen que estar de acuerdo.
    """
    return abs(nuevo) <= abs(actual) and nuevo * actual >= 0


def hay_que_liquidar(m: Margen) -> bool:
    return m.bruta > 0 and m.equity < MARGEN_MANTENIMIENTO * m.bruta


def caida_que_liquida(apalancamiento: float) -> float:
    """
    Cuánto tiene que moverse en contra la cartera entera para que la liquiden,
    partiendo de este apalancamiento. Con x apalancamiento y un movimiento d en
    contra: capital 1 - x·d, exposición x·(1 - d); se liquida cuando
    1 - x·d < M·x·(1 - d), o sea d > (1 - M·x) / (x·(1 - M)).
    """
    if apalancamiento <= 0:
        return math.inf
    return max(0.0, (1 - MARGEN_MANTENIMIENTO * apalancamiento)
               / (apalancamiento * (1 - MARGEN_MANTENIMIENTO)))


def interes(deuda: float, segundos: float) -> float:
    """Lo que cuesta deber `deuda` dólares durante `segundos`."""
    if deuda <= 0 or segundos <= 0:
        return 0.0
    return deuda * TASA_PRESTAMO_ANUAL * segundos / SEGUNDOS_POR_ANIO


# ── La respuesta del modelo ─────────────────────────────────────────────────

@dataclass(frozen=True)
class Vista:
    peso: float          # fracción del capital, 0..1 (-1..1 en la cartera con cortos)
    prob_sube: float     # probabilidad de que el próximo cierre sea más alto
    horizonte: str
    tesis: str
    cambiaria_si: str


@dataclass(frozen=True)
class Decision:
    resumen: str
    vistas: dict[str, Vista]
    avisos: tuple[str, ...] = ()

    @property
    def pesos(self) -> dict[str, float]:
        return {k: v.peso for k, v in self.vistas.items()}


def _numero(x: object) -> float | None:
    if isinstance(x, bool):          # True es un int en Python: no es un peso
        return None
    if isinstance(x, (int, float)):
        v = float(x)
    elif isinstance(x, str):
        try:
            v = float(x.strip().replace(",", "."))
        except ValueError:
            return None
    else:
        return None
    return v if math.isfinite(v) else None


def _texto(x: object, largo: int) -> str:
    if not isinstance(x, str):
        return ""
    t = " ".join(x.split())
    return t if len(t) <= largo else t[: largo - 1] + "…"


def validar_decision(args: object, cortos: bool = False,
                     tope: float = 1.0) -> tuple[Decision | None, str | None]:
    """
    Convierte lo que mandó el modelo en una Decision, o explica qué está mal.

    El error vuelve AL MODELO como resultado de la herramienta, para que corrija
    y reintente dentro de la misma conversación. Por eso está escrito como se le
    hablaría a quien lo tiene que arreglar.

    Lo único que se tolera sin rechazar es un exceso de hasta 5% en la suma de
    pesos: es redondeo, y se escala. Más que eso es apalancamiento, y no se
    adivina qué quiso decir.

    Con `cortos` un peso puede ir de -1 a 1 (negativo = vendido en corto) y lo
    que se limita es la suma de los valores absolutos: un corto de 30% ocupa
    tanto capital como una compra de 30%. Sin eso, 100% comprado y 100% vendido
    sumaría cero y sería apalancamiento x2 disfrazado.

    `tope` es la cartera 6: cada peso puede ir de -tope a tope y la suma en valor
    absoluto llegar a `tope`. Con tope 1 los mensajes son los de siempre, letra
    por letra: son lo que leen la 1, la 2 y la 5 cuando se equivocan.
    """
    if not isinstance(args, dict):
        return None, "la decisión tiene que ser un objeto JSON con 'resumen' y 'activos'"
    resumen = _texto(args.get("resumen"), 1200)
    if not resumen:
        return None, "falta 'resumen' (tu lectura del mercado en 2 a 4 oraciones)"
    lista = args.get("activos")
    if not isinstance(lista, list):
        return None, "falta la lista 'activos', con un elemento por activo"

    vistas: dict[str, Vista] = {}
    for item in lista:
        if not isinstance(item, dict):
            return None, "cada elemento de 'activos' tiene que ser un objeto"
        clave = str(item.get("activo", "")).strip().upper()
        if clave not in POR_CLAVE:
            return None, (f"activo desconocido: {clave or '(vacío)'}. "
                          f"Los válidos son {', '.join(CLAVES)}")
        if clave in vistas:
            return None, f"{clave} aparece dos veces"
        peso = _numero(item.get("peso_objetivo"))
        minimo = -tope if cortos else 0.0
        if peso is None or not minimo <= peso <= tope:
            return None, (f"{clave}: peso_objetivo tiene que ser un número entre "
                          f"{minimo:g} y {tope:g}")
        prob = _numero(item.get("prob_sube_manana"))
        if prob is None or not 0.0 <= prob <= 1.0:
            return None, f"{clave}: prob_sube_manana tiene que ser un número entre 0 y 1"
        horizonte = str(item.get("horizonte", "")).strip().lower()
        if horizonte not in HORIZONTES:
            return None, f"{clave}: horizonte tiene que ser uno de {', '.join(HORIZONTES)}"
        tesis = _texto(item.get("tesis"), 600)
        if not tesis:
            return None, f"{clave}: falta la tesis (por qué este peso)"
        vistas[clave] = Vista(peso, prob, horizonte, tesis,
                              _texto(item.get("cambiaria_si"), 300))

    faltan = [c for c in CLAVES if c not in vistas]
    if faltan:
        return None, f"faltan activos: {', '.join(faltan)}. Van los siete, aunque sea con peso 0"

    avisos: list[str] = []
    total = sum(abs(v.peso) for v in vistas.values())
    if total > tope + 1e-9:
        if total > tope * 1.05:
            if tope > 1.0:
                return None, (f"los pesos suman {total:.0%} contando los cortos en positivo "
                              f"y el máximo es {tope:.0%}: podés exponerte hasta {tope:g} "
                              f"veces tu capital, no más")
            if cortos:
                return None, (f"los pesos suman {total:.0%} contando los cortos en positivo "
                              f"y el máximo es 100%: no hay apalancamiento. Un corto de 30% "
                              f"ocupa tanto capital como una compra de 30%")
            return None, (f"los pesos suman {total:.0%} y el máximo es 100%: "
                          f"no hay apalancamiento. Lo que no asignes queda en efectivo")
        vistas = {k: replace(v, peso=v.peso * tope / total) for k, v in vistas.items()}
        avisos.append(f"los pesos sumaban {total:.1%}: se escalaron a {tope:.0%}")
    return Decision(resumen, vistas, tuple(avisos)), None


# ── Órdenes ─────────────────────────────────────────────────────────────────

def ordenes(actuales: dict[str, float], objetivo: dict[str, float], equity: float,
            claves: tuple[str, ...] | list[str] = CLAVES) -> dict[str, float]:
    """
    Dólares a mover por activo para llegar del peso actual al objetivo.
    Positivo = comprar, negativo = vender. Lo que no llega al mínimo no se mueve.
    """
    out: dict[str, float] = {}
    for c in claves:
        delta = (objetivo.get(c, 0.0) - actuales.get(c, 0.0)) * equity
        if abs(delta) >= ORDEN_MINIMA_USD:
            out[c] = delta
    return out


def pesos_comprar_y_esperar() -> dict[str, float]:
    """La canasta en partes iguales. Se compra una vez y no se toca más."""
    return {c: 1.0 / len(CLAVES) for c in CLAVES}


# ── El control al azar ──────────────────────────────────────────────────────

def rng_del_dia(dia: date) -> random.Random:
    """Azar reproducible: el mismo día da siempre la misma moneda."""
    return random.Random(f"alpha-bot-azar-{dia.isoformat()}")


def pesos_azar(rng: random.Random) -> dict[str, float]:
    """
    Una cartera al azar: siete activos más el efectivo, con pesos de una
    Dirichlet(1,…,1) —todas las carteras posibles igual de probables—. En
    promedio deja un octavo en efectivo, que es razonable para alguien que no
    sabe nada.
    """
    crudos = [rng.expovariate(1.0) for _ in range(len(CLAVES) + 1)]
    total = sum(crudos)
    return {c: crudos[i] / total for i, c in enumerate(CLAVES)}


def prob_cambio_azar(dias_con_ordenes: int, dias: int) -> float:
    """
    Qué tan seguido cambia de cartera el control al azar: tan seguido como la
    cartera 1. Si la 1 opera cada tres días y el azar todos, el azar pagaría
    comisiones de más y la comparación estaría rota a favor de DeepSeek.

    Regla de Laplace: arranca en 50% sin datos y converge a la frecuencia real.
    """
    return (dias_con_ordenes + 1) / (dias + 2)


# ── El calendario ───────────────────────────────────────────────────────────

def dia_de_decision(ahora: datetime) -> date:
    """El día de una decisión es el de Nueva York, no el de UTC."""
    return ahora.astimezone(NUEVA_YORK).date()


def toca_decidir(ahora: datetime, ok_hoy: bool, intentos_hoy: int) -> bool:
    """
    ¿Le toca a una cartera de DeepSeek decidir ahora?

    Una vez por día, desde las 16:30 de Nueva York, y la primera también: si la
    clave aparece a la mañana, el experimento arranca esa tarde. Hasta el
    02/11/2026 el arranque no esperaba, y eso hacía a la primera decisión
    distinta de todas: veía los ETFs con la sesión abierta y dejaba más de 26 h
    hasta la segunda, que el healthcheck leía como una caída.

    Todo sale de la base y no de la memoria, así que un reinicio no dispara una
    decisión extra (lo que le pasaba al trend, F5-A).
    """
    if ok_hoy or intentos_hoy >= MAX_INTENTOS_POR_DIA:
        return False
    return ahora.astimezone(NUEVA_YORK).time() >= HORA_DECISION


def es_hora_pico(ts: datetime) -> bool:
    """
    Horario de precio pleno de DeepSeek: 01-04 y 06-10 UTC de lunes a viernes.
    Fuera de eso cobran la mitad (api-docs.deepseek.com, leído el 02/11/2026). No
    se descuentan los feriados chinos: si eso falla, el costo se sobreestima.
    """
    u = ts.astimezone(UTC)
    if u.weekday() >= 5:
        return False
    return 1 <= u.hour < 4 or 6 <= u.hour < 10


def costo_tokens(uso: dict, precios: dict, pico: bool) -> float:
    """Costo en dólares de una llamada, con los precios de hora pico por millón."""
    factor = 1.0 if pico else 0.5
    hit = int(uso.get("prompt_cache_hit_tokens") or 0)
    miss = uso.get("prompt_cache_miss_tokens")
    if miss is None:
        miss = max(int(uso.get("prompt_tokens") or 0) - hit, 0)
    salida = int(uso.get("completion_tokens") or 0)
    return factor * (hit * precios["entrada_cache"] + int(miss) * precios["entrada"]
                     + salida * precios["salida"]) / 1_000_000


# ── Sesiones de Wall Street ─────────────────────────────────────────────────

@dataclass(frozen=True)
class Barra:
    inicio: datetime        # apertura de la sesión, en UTC
    sesion: date            # día de la sesión en Nueva York
    apertura: float | None
    cierre: float | None


def primera_sesion_despues(barras: list[Barra], momento: datetime) -> Barra | None:
    """La primera sesión que abre DESPUÉS de un momento (la de una orden pendiente)."""
    for b in sorted(barras, key=lambda b: b.inicio):
        if b.inicio > momento:
            return b
    return None


def apertura_firme(barra: Barra, ahora: datetime) -> bool:
    return barra.apertura is not None and ahora >= barra.inicio + MARGEN_APERTURA


def sesion_terminada(sesion: date, ahora: datetime) -> bool:
    et = ahora.astimezone(NUEVA_YORK)
    return sesion < et.date() or (sesion == et.date() and et.time() >= CIERRE_FIRME)


def ultimo_cierre_posible(ahora: datetime) -> date:
    """
    El día de la última sesión que pudo haber cerrado (lunes a viernes). Ignora
    los feriados: ese día se le pregunta a Yahoo de más, sin consecuencias.
    """
    d = ahora.astimezone(NUEVA_YORK)
    dia = d.date() if d.time() >= CIERRE_FIRME else d.date() - timedelta(days=1)
    while dia.weekday() >= 5:
        dia -= timedelta(days=1)
    return dia


def sesion_siguiente_cerrada(barras: list[Barra], sesion_ref: date,
                             ahora: datetime) -> Barra | None:
    """El cierre que resuelve una predicción de ETF: la sesión siguiente, terminada."""
    for b in sorted(barras, key=lambda b: b.inicio):
        if b.sesion > sesion_ref and b.cierre is not None:
            return b if sesion_terminada(b.sesion, ahora) else None
    return None


# ── Lo que ve el modelo y cómo se lo mide ───────────────────────────────────

def indicadores(cierres: list[float], dias_por_anio: int = 252) -> dict:
    """
    Resumen de un historial de cierres diarios: retornos, distancia a sus medias,
    volatilidad, y dónde está contra el último año. Lo que un trader miraría de
    un vistazo en el gráfico, en números.
    """
    n = len(cierres)
    if n == 0:
        return {}
    ult = cierres[-1]

    def ret(d: int) -> float | None:
        return ult / cierres[-1 - d] - 1 if n > d and cierres[-1 - d] else None

    def media(d: int) -> float | None:
        return sum(cierres[-d:]) / d if n >= d else None

    vol = None
    if n >= 21:
        logs = [math.log(cierres[i] / cierres[i - 1]) for i in range(n - 20, n)]
        m = sum(logs) / len(logs)
        vol = math.sqrt(sum((x - m) ** 2 for x in logs) / (len(logs) - 1)
                        * dias_por_anio)
    anio = cierres[-dias_por_anio:]
    pico, caida = anio[0], 0.0
    for x in anio:
        pico = max(pico, x)
        caida = max(caida, 1 - x / pico)
    alto, bajo = max(anio), min(anio)
    m50, m200 = media(50), media(200)
    return {
        "ultimo": ult,
        "ret_1d": ret(1), "ret_5d": ret(5), "ret_20d": ret(20),
        "ret_60d": ret(60), "ret_1a": ret(dias_por_anio),
        "vs_media_50": ult / m50 - 1 if m50 else None,
        "vs_media_200": ult / m200 - 1 if m200 else None,
        "vol_anual": vol,
        "caida_max_1a": caida,
        "pos_rango_1a": (ult - bajo) / (alto - bajo) if alto > bajo else None,
    }


def puntaje(prob: float, subio: bool) -> tuple[bool | None, float]:
    """
    Acierto y puntaje de Brier de una predicción.

    El acierto es None si dijo 50%: "no sé" no es acertar ni errar. El Brier
    castiga la confianza equivocada: decir 90% y errar cuesta 0,81; decir 50%
    cuesta siempre 0,25, que es la vara de tirar una moneda.
    """
    acierto = None if prob == 0.5 else (prob > 0.5) == subio
    return acierto, (prob - (1.0 if subio else 0.0)) ** 2
