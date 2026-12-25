"""
Trader DeepSeek — contabilidad de cada cartera (I/O: base de datos).

Misma lección que src/trend/portfolio.py, aplicada desde el día uno: TODO el
estado se deriva de `llm_trades`, la única fuente de verdad. El efectivo y las
tenencias se reconstruyen sumando esa tabla, así que un reinicio no puede perder
nada: no hay nada guardado solo en memoria.

Son cinco carteras independientes, una por variante, cada una con sus $1.000.
Ninguna ve la plata de otra.

La 5 puede vender en corto (EXP-05): su tenencia de un activo puede ser NEGATIVA.
La cuenta no cambia: vender en corto suma la venta al efectivo y deja la
cantidad en negativo, y el capital (efectivo + cantidad × precio) baja si el
activo sube. No se cobra el costo de mantener el corto (préstamo del ETF,
funding del perpetuo): está anotado como simplificación en el pre-registro.

La 6 puede además apalancarse (EXP-06): su efectivo puede ser NEGATIVO (plata
prestada) y paga interés por todo lo expuesto encima de su capital. El interés
se anota en `llm_intereses` y el efectivo se reconstruye restándolo: sigue sin
haber nada guardado solo en memoria.
"""

from __future__ import annotations

import asyncio
import logging
import math
from datetime import UTC, datetime

from src import db
from src.llm_trader import core

log = logging.getLogger("alpha_bot.llm_trader.portfolio")


class CarteraLLM:
    def __init__(self, variante: str, inicial: float):
        self.variante = variante
        self.inicial = float(inicial)
        self.efectivo = float(inicial)
        self.tenencias: dict[str, float] = {}      # activo -> cantidad
        self.pico = float(inicial)
        # Las órdenes del día y el vigía de la 6 corren en el mismo proceso: sin
        # esto, una liquidación podía colarse entre dos órdenes de una decisión
        # (cada orden espera a la base) y operar sobre una cartera a medio armar.
        self.candado = asyncio.Lock()
        self.intereses = 0.0                       # pagados en total (solo la 6)
        self.ultimo_interes: datetime | None = None

    @property
    def apalancada(self) -> bool:
        return self.variante in core.CON_APALANCAMIENTO

    async def init(self) -> None:
        """Reconstruye efectivo y tenencias desde llm_trades (autoritativo)."""
        filas = await db.fetch_all(
            "SELECT activo, lado, usd, cantidad, costo_usd FROM llm_trades "
            "WHERE variante = %s ORDER BY id", (self.variante,))
        efectivo = self.inicial
        tenencias: dict[str, float] = {}
        for r in filas or []:
            usd, qty, costo = float(r["usd"]), float(r["cantidad"]), float(r["costo_usd"])
            signo = 1 if r["lado"] == "COMPRA" else -1
            efectivo -= signo * usd + costo
            tenencias[r["activo"]] = tenencias.get(r["activo"], 0.0) + signo * qty
        # Misma regla para todas: el efectivo es lo operado menos los intereses.
        # Solo la 6 paga, así que en las demás la suma es cero.
        pagado = await db.fetch_required(
            "SELECT COALESCE(SUM(usd), 0) AS s, MAX(timestamp) AS t FROM llm_intereses "
            "WHERE variante = %s", (self.variante,))
        self.intereses = float(pagado["s"])
        self.ultimo_interes = pagado["t"]
        self.efectivo = efectivo - self.intereses
        self.tenencias = {a: q for a, q in tenencias.items() if abs(q) > 1e-12}

        # El pico sale del máximo equity registrado, no de un acumulador (F1-C del
        # trend: un acumulador se pierde si el proceso muere antes de guardarlo).
        pico = await db.fetch_one(
            "SELECT GREATEST(COALESCE(MAX(pico), 0), COALESCE(MAX(equity), 0)) AS p "
            "FROM llm_snapshots WHERE variante = %s", (self.variante,))
        if pico and pico["p"]:
            self.pico = max(self.pico, float(pico["p"]))
        log.info("Cartera %s: %d órdenes -> efectivo $%.2f | tenencias %s",
                 self.variante, len(filas or []), self.efectivo, self.tenencias or "(ninguna)")

    def equity(self, precios: dict[str, float]) -> float:
        return self.efectivo + sum(q * precios.get(a, 0.0) for a, q in self.tenencias.items())

    def pesos(self, precios: dict[str, float]) -> dict[str, float]:
        eq = self.equity(precios)
        if eq <= 0:
            return {}
        return {a: q * precios.get(a, 0.0) / eq for a, q in self.tenencias.items()}

    def margen(self, precios: dict[str, float]) -> core.Margen:
        return core.margen(self.efectivo, self.tenencias, precios)

    async def cobrar_intereses(self, precios: dict[str, float], ahora: datetime) -> float:
        """
        Cobra el interés de la plata prestada desde el último cobro hasta `ahora`,
        con la deuda de ahora. Se llama cada hora y ANTES de cada orden o
        liquidación: así cada tramo se cobra con la deuda que tuvo, y no con la
        que quedó después de operar.

        Si el bot estuvo caído, el tramo largo se cobra con la deuda de ahora,
        que es la que hubo: sin el bot no se opera ni se liquida nada.

        Solo la 6. Sin todos los precios no se sabe cuánto se debe: no se cobra,
        y el tramo se cobra entero en la vuelta siguiente.
        """
        if not self.apalancada or core.faltantes(precios):
            return 0.0
        deuda = self.margen(precios).deuda
        segundos = (max(0.0, (ahora - self.ultimo_interes).total_seconds())
                    if self.ultimo_interes else 0.0)
        usd = core.interes(deuda, segundos)
        await db.execute(
            "INSERT INTO llm_intereses (timestamp, variante, deuda_usd, segundos, "
            "tasa_anual, usd) VALUES (%s, %s, %s, %s, %s, %s)",
            (ahora, self.variante, deuda, segundos, core.TASA_PRESTAMO_ANUAL, usd))
        self.efectivo -= usd
        self.intereses += usd
        self.ultimo_interes = ahora
        return usd

    def _recortar_apalancada(self, activo: str, usd: float, precio: float,
                             precios: dict[str, float] | None) -> float:
        """
        La baranda de la 6: una orden que AGRANDA una posición no puede dejar la
        exposición bruta por encima del tope de veces el capital, y con el margen
        debajo del mínimo no se agranda nada (un broker no deja abrir posiciones a
        una cuenta que está para liquidar). Una que la achica pasa siempre. El
        límite de verdad es la decisión validada; esto es por si algo llega mal, o
        si los precios se movieron entre la decisión y la apertura.
        """
        actual = self.tenencias.get(activo, 0.0) * precio
        nueva = actual + usd
        if core.achica(actual, nueva):
            return usd
        px = {**(precios or {}), activo: precio}
        if core.faltantes(px):
            log.error("%s: sin todos los precios no se sabe el capital; no se agranda %s",
                      self.variante, activo)
            return 0.0
        m = self.margen(px)
        if m.equity <= 0 or core.hay_que_liquidar(m):
            log.warning("%s: margen debajo del mínimo; no se agranda %s", self.variante, activo)
            return 0.0
        tope = core.tope_de(self.variante)
        permitido = max(0.0, tope * m.equity - (m.bruta - abs(actual)))
        if abs(nueva) > permitido:
            log.warning("%s: %s recortado a $%.2f para no pasar de %gx", self.variante,
                        activo, permitido, tope)
            nueva = math.copysign(permitido, nueva)
        return nueva - actual

    async def operar(self, activo: str, usd: float, precio: float, motivo: str,
                     momento: datetime | None = None, decision_id: int | None = None,
                     precios: dict[str, float] | None = None) -> bool:
        """
        Registra una orden de papel y actualiza la cartera. `usd` > 0 compra,
        < 0 vende. Devuelve False si no se hizo (monto o precio inválidos).

        La compra se recorta al efectivo disponible MENOS su propia comisión,
        con un colchón de 0,5% por el movimiento del precio (misma regla del
        trend). La venta se recorta a lo que hay, salvo en la cartera con cortos:
        ahí puede pasar a negativo, pero el corto que queda no puede superar el
        efectivo que había. El límite de verdad es el de la decisión validada
        (suma de pesos en valor absoluto ≤ 100%); este es la baranda por si algo
        llega mal hasta acá.

        En la 6 el efectivo puede quedar negativo (plata prestada) y la baranda
        es otra: la exposición bruta, con `precios` de todos los activos para
        saber el capital (ver _recortar_apalancada).
        """
        if precio is None or not precio > 0:
            log.error("%s: precio inválido para %s (%r), no se opera",
                      self.variante, activo, precio)
            return False
        tasa = core.costo_por_lado(activo)
        if self.apalancada:
            usd = self._recortar_apalancada(activo, usd, precio, precios)
        elif usd > 0:
            usd = min(usd, self.efectivo / (1.005 + tasa))
        elif self.variante in core.CON_CORTOS:
            usd = max(usd, -(self.tenencias.get(activo, 0.0) * precio + max(self.efectivo, 0.0)))
        else:
            usd = max(usd, -self.tenencias.get(activo, 0.0) * precio)
        # Debajo del mínimo no se opera, salvo para cerrar una posición entera:
        # si no, un resto de $6 de BTC no se podía liquidar nunca, y la
        # liquidación se repetía con cada precio. Las órdenes del día ya filtran
        # el mínimo antes de llegar acá, así que para ellas no cambia nada.
        cierra_todo = abs(self.tenencias.get(activo, 0.0) * precio + usd) < 0.01
        if abs(usd) < core.ORDEN_MINIMA_USD and not (cierra_todo and abs(usd) >= 0.01):
            return False

        lado = "COMPRA" if usd > 0 else "VENTA"
        monto = abs(usd)
        cantidad = monto / precio
        costo = monto * tasa
        momento = momento or datetime.now(UTC)
        await db.execute(
            "INSERT INTO llm_trades (timestamp, variante, activo, lado, usd, cantidad, "
            "precio, costo_usd, motivo, decision_id) "
            "VALUES (%s, %s, %s, %s, %s, %s, %s, %s, %s, %s)",
            (momento, self.variante, activo, lado, monto, cantidad, precio, costo,
             motivo[:300], decision_id))
        signo = 1 if lado == "COMPRA" else -1
        self.efectivo -= signo * monto + costo
        self.tenencias[activo] = self.tenencias.get(activo, 0.0) + signo * cantidad
        if abs(self.tenencias[activo]) * precio < 0.01:
            self.tenencias.pop(activo, None)      # polvo de redondeo
        log.info("%s: %s %s $%.2f @ %.2f (costo $%.2f)",
                 self.variante, lado, activo, monto, precio, costo)
        return True

    async def snapshot(self, precios: dict[str, float]) -> float:
        eq = self.equity(precios)
        self.pico = max(self.pico, eq)
        caida = (self.pico - eq) / self.pico * 100 if self.pico > 0 else 0.0
        pesos = self.pesos(precios)
        # Invertido = exposición bruta: un corto cuenta en positivo, porque es
        # capital en riesgo igual que una compra. Sin cortos es lo mismo que antes.
        invertido = sum(abs(q * precios.get(a, 0.0)) for a, q in self.tenencias.items())
        tenencias = " · ".join(f"{a} {pesos[a] * 100:.0f}%"
                               for a in core.CLAVES if abs(pesos.get(a, 0)) >= 0.005)
        await db.execute(
            "INSERT INTO llm_snapshots (timestamp, variante, equity, efectivo, invertido, "
            "exposicion_pct, pico, caida_pct, tenencias) "
            "VALUES (%s, %s, %s, %s, %s, %s, %s, %s, %s)",
            (datetime.now(UTC), self.variante, eq, self.efectivo, invertido,
             invertido / eq * 100 if eq > 0 else 0.0, self.pico, round(caida, 3),
             tenencias or "todo en efectivo"))
        return eq
