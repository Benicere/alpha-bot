"""
Trader DeepSeek — órdenes pendientes (I/O: base y mercado).

Cada decisión deja un OBJETIVO por activo en `llm_pendientes` ("llevar SPY a
20%"), y esto lo ejecuta cuando corresponde:

- Cripto: en la primera vuelta con precios, o sea enseguida.
- ETFs: en la apertura de la sesión siguiente a la decisión, AL PRECIO DE
  APERTURA oficial. Es lo que haría una orden "a la apertura" de un broker: el
  modelo decidió con el cierre de ayer y no ve nada del día en que se ejecuta.
  Si el bot estaba caído a las 9:30, se ejecuta después con ese mismo precio de
  apertura, que es el que habría tenido la orden.

Se guarda el peso y no los dólares porque eso es lo que decide un trader: "quiero
20% en SPY". Los dólares se calculan al ejecutar, con el capital de ese momento.

Una fricción deliberada y documentada: si para comprar cripto a la noche hacía
falta vender un ETF primero, la compra se recorta al efectivo que había y la
diferencia queda en efectivo hasta la decisión siguiente. Es lo que le pasaría a
cualquiera con una cuenta, y la decisión del día siguiente lo ve y lo corrige.
"""

from __future__ import annotations

import logging
from datetime import UTC, datetime, timedelta

from src import db
from src.llm_trader import core

log = logging.getLogger("alpha_bot.llm_trader.ejecucion")


def ultima_apertura_posible(ahora: datetime) -> datetime:
    """
    La última apertura de Wall Street que pudo haber ocurrido (lunes a viernes,
    9:30 de Nueva York más el margen para que el dato quede firme). Sirve para no
    preguntarle a Yahoo cada 15 minutos por órdenes que no pueden ejecutarse.
    Ignora los feriados: ese día pregunta de más, sin consecuencias.
    """
    et = ahora.astimezone(core.NUEVA_YORK)
    for atras in range(8):
        d = et.date() - timedelta(days=atras)
        if d.weekday() >= 5:
            continue
        apertura = datetime(d.year, d.month, d.day, 9, 30, tzinfo=core.NUEVA_YORK)
        if apertura + core.MARGEN_APERTURA <= ahora:
            return apertura.astimezone(UTC)
    return (ahora - timedelta(days=8)).astimezone(UTC)


async def reemplazar_objetivo(variante: str, objetivo: dict[str, float],
                              decision_id: int, ahora: datetime) -> None:
    """
    La decisión nueva reemplaza a lo que haya quedado sin ejecutar de la anterior.
    Una liquidación de la 6 (vigia.py) es una decisión más, con todo a cero.
    """
    await db.execute(
        "UPDATE llm_pendientes SET estado = 'reemplazada', resuelta_at = %s "
        "WHERE variante = %s AND estado = 'pendiente'", (ahora, variante))
    await db.execute_many(
        "INSERT INTO llm_pendientes (creada, variante, activo, peso_objetivo, "
        "decision_id, estado) VALUES (%s, %s, %s, %s, %s, 'pendiente')",
        [(ahora, variante, c, float(objetivo.get(c, 0.0)), decision_id)
         for c in core.CLAVES])


def _puede_ejecutarse(p: dict, corte: datetime) -> bool:
    """Cripto, siempre. Un ETF, si hubo una apertura desde que se creó la orden."""
    return core.POR_CLAVE[p["activo"]].tipo == "cripto" or p["creada"] < corte


async def hay_ejecutables(ahora: datetime) -> bool:
    filas = await db.fetch_all(
        "SELECT activo, creada FROM llm_pendientes WHERE estado = 'pendiente'")
    corte = ultima_apertura_posible(ahora)
    return any(_puede_ejecutarse(f, corte) for f in filas or [])


async def ejecutar_pendientes(mercado, carteras: dict, ahora: datetime) -> int:
    """Ejecuta lo que ya se puede ejecutar. Devuelve cuántas órdenes salieron."""
    pend = await db.fetch_all(
        "SELECT id, creada, variante, activo, peso_objetivo, decision_id "
        "FROM llm_pendientes WHERE estado = 'pendiente' ORDER BY id")
    if not pend:
        return 0

    # Las barras se piden solo para las órdenes de ETFs que ya pueden salir: las
    # recién creadas esperan la apertura siguiente, y pedirlas era gastar cinco
    # llamadas a Yahoo en cada decisión.
    corte = ultima_apertura_posible(ahora)
    etfs = sorted({p["activo"] for p in pend
                   if core.POR_CLAVE[p["activo"]].tipo == "etf" and _puede_ejecutarse(p, corte)})
    barras = {c: await mercado.barras(c, dias=10) for c in etfs}
    precios = await mercado.precios()
    faltan = core.faltantes(precios)
    if faltan:
        # Sin el precio de todo no se sabe cuánto vale la cartera, y el peso
        # objetivo no se puede traducir a dólares (F1-E del trend). Se reintenta.
        log.warning("Órdenes pendientes en espera: falta el precio de %s", faltan)
        return 0

    n = 0
    for variante in core.VARIANTES:
        listas = []                        # (pendiente, precio, momento de ejecución)
        for p in (p for p in pend if p["variante"] == variante):
            if core.POR_CLAVE[p["activo"]].tipo == "cripto":
                listas.append((p, precios[p["activo"]], ahora))
                continue
            b = core.primera_sesion_despues(barras.get(p["activo"], []), p["creada"])
            if b is not None and b.apertura is not None and core.apertura_firme(b, ahora):
                listas.append((p, b.apertura, b.inicio))
        if not listas:
            continue

        cartera = carteras[variante]
        async with cartera.candado:
            n += await _ejecutar_cartera(cartera, listas, precios, ahora)
    return n


async def _ejecutar_cartera(cartera, listas: list, precios: dict[str, float],
                            ahora: datetime) -> int:
    px = dict(precios)
    for p, precio, _ in listas:
        px[p["activo"]] = precio
    # El tramo hasta ahora se cobra con la deuda de antes de operar (solo la 6
    # paga; en las demás no hace nada).
    await cartera.cobrar_intereses(px, ahora)
    equity = cartera.equity(px)
    actuales = cartera.pesos(px)

    def delta(item) -> float:
        p = item[0]
        return (float(p["peso_objetivo"]) - actuales.get(p["activo"], 0.0)) * equity

    def achica_primero(item) -> tuple[bool, float]:
        p = item[0]
        return (not core.achica(actuales.get(p["activo"], 0.0), float(p["peso_objetivo"])),
                delta(item))

    # Vender primero: libera el efectivo con el que se compra después. En la 6,
    # que no depende del efectivo sino de la exposición, va primero lo que la
    # achica: pasar de 300% en SPY a -300% en BTC vendiendo BTC antes que SPY
    # chocaría con el tope y el corto quedaría en cero. El orden tiene que
    # coincidir con la baranda que aplica operar(): por eso la 5, que se frena
    # por efectivo, sigue con el de siempre.
    orden = sorted(listas, key=achica_primero if cartera.apalancada else delta)
    n = 0
    for item in orden:
        p, precio, momento = item
        if float(p["peso_objetivo"]) == 0.0 and cartera.tenencias.get(p["activo"]):
            usd = -cartera.tenencias[p["activo"]] * precio     # salir del todo
        elif equity <= 0:
            usd = 0.0       # quebrada: puede cerrar, pero no hay capital que repartir
        else:
            usd = delta(item)
        if abs(usd) >= core.ORDEN_MINIMA_USD:
            motivo = (f"llevar {p['activo']} a {float(p['peso_objetivo']) * 100:.0f}% "
                      f"(decisión {p['decision_id']})")
            if await cartera.operar(p["activo"], usd, precio, motivo, momento,
                                    p["decision_id"], precios=px):
                n += 1
        await db.execute(
            "UPDATE llm_pendientes SET estado = 'ejecutada', resuelta_at = %s "
            "WHERE id = %s", (ahora, p["id"]))
    return n
