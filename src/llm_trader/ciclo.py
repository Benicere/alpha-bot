"""
Trader DeepSeek — la decisión del día de las cinco carteras.

Cuándo arranca el experimento: en la primera vuelta en que DeepSeek contesta
bien. Hasta entonces no hay snapshots ni órdenes de NINGUNA cartera, ni siquiera
de los controles: las cuatro tienen que arrancar el mismo día con el mismo
capital, o la comparación mide en qué momento entró cada una y no cómo decide.

Lo que pasa si falta la clave, se acaba el saldo o se llega al tope de gasto: las
carteras de DeepSeek se quedan quietas con lo que tienen (un trader sin cerebro no
opera) y los controles siguen. Queda anotado una vez por día, para el tablero y
el healthcheck, sin llenar la base.

La cartera 5 (con cortos, EXP-05) se sumó el 11/11/2026 con el experimento ya en
marcha: arranca sola el día de su primera decisión buena, cuenta sus propios
días y no se fotografía antes (si no, el gráfico mostraría días de $1.000
quietos que no fueron decisión de nadie). La 6 (apalancada, EXP-06) igual, desde
el 16/11/2026.
"""

from __future__ import annotations

import html
import logging
from datetime import UTC, date, datetime, timedelta

from psycopg.types.json import Jsonb

from src import db
from src.llm_trader import cerebro as cerebro_mod
from src.llm_trader import consigna, core, ejecucion
from src.utils import metricas

log = logging.getLogger("alpha_bot.llm_trader.ciclo")

# Lo que cada estado le dice al dueño, y si hace falta que haga algo.
AVISOS = {
    "clave_invalida": "🔑 DeepSeek rechazó la clave. Revisar DEEPSEEK_API_KEY en el .env del VPS.",
    "sin_saldo": "💸 La cuenta de DeepSeek no tiene saldo. Las carteras de DeepSeek (1, 2, "
                 "5 y 6) quedan quietas hasta que se cargue.",
    "tope_mensual": "🧯 Se llegó al tope de gasto del mes. Las carteras de DeepSeek (1, 2, 5 "
                    "y 6) quedan quietas hasta el mes que viene (o hasta subir "
                    "llm_trader.tope_mensual_usd).",
}


# ── Consultas ───────────────────────────────────────────────────────────────

async def inicio_del_experimento() -> datetime | None:
    """Cuándo contestó bien DeepSeek por primera vez. None = todavía no arrancó."""
    r = await db.fetch_one(
        "SELECT MIN(timestamp) AS t FROM llm_decisiones "
        "WHERE estado = 'ok' AND variante = ANY(%s)", (list(core.VARIANTES_LLM),))
    return r["t"] if r and r["t"] else None


async def primer_dia(variante: str) -> date | None:
    """
    El día (de Nueva York) de la primera decisión buena de UNA cartera: desde
    ahí cuenta sus días. Sale de la columna `dia` y no del timestamp, que es la
    hora en que se escribió la fila.
    """
    r = await db.fetch_one(
        "SELECT MIN(dia) AS d FROM llm_decisiones "
        "WHERE estado = 'ok' AND variante = %s", (variante,))
    return r["d"] if r and r["d"] else None


async def arrancadas(carteras: dict) -> list:
    """Las carteras que ya decidieron alguna vez: las únicas que se fotografían."""
    filas = await db.fetch_all(
        "SELECT DISTINCT variante FROM llm_decisiones WHERE estado = 'ok'")
    ya = {f["variante"] for f in filas or []}
    return [c for v, c in carteras.items() if v in ya]


async def _estado_del_dia(dia: date) -> dict[str, tuple[bool, int, int]]:
    """
    Por cartera: (decidió bien hoy, intentos, filas). Un intento es una llamada a
    DeepSeek, la única que llena `duracion_s`. Las filas que solo anotan por qué
    no se llamó (sin clave, sin saldo, tope del mes) no gastan intentos: si no,
    cargar la clave a la tarde dejaba dos de los tres. Sí cuentan como filas,
    para que ese aviso se anote una vez por día y no en cada vuelta.

    Una cartera quebrada cuenta como "ya decidió hoy": no hay nada que decidir,
    y si no, cada vuelta repetía el Telegram del día. Una liquidación no cuenta
    como fila: la anota el vigía, no la decisión, y no debe tapar el aviso de
    ese día.
    """
    filas = await db.fetch_all(
        "SELECT variante, BOOL_OR(estado IN ('ok', 'quebrada')) AS ok, "
        "COUNT(*) FILTER (WHERE duracion_s IS NOT NULL) AS intentos, "
        "COUNT(*) FILTER (WHERE estado <> 'liquidacion') AS filas "
        "FROM llm_decisiones WHERE dia = %s GROUP BY variante", (dia,))
    return {f["variante"]: (bool(f["ok"]), int(f["intentos"]), int(f["filas"]))
            for f in filas or []}


async def gasto_del_mes(ahora: datetime) -> float:
    inicio = ahora.astimezone(UTC).replace(day=1, hour=0, minute=0, second=0, microsecond=0)
    r = await db.fetch_one(
        "SELECT COALESCE(SUM(costo_usd), 0) AS g FROM llm_decisiones WHERE timestamp >= %s",
        (inicio,))
    return float(r["g"]) if r else 0.0


async def _diario(variante: str) -> list[dict]:
    filas = await db.fetch_all(
        "SELECT dia, resumen, pesos FROM llm_decisiones WHERE variante = %s "
        "AND estado = 'ok' ORDER BY timestamp DESC LIMIT %s",
        (variante, core.DIAS_DIARIO))
    return [{"dia": f["dia"].strftime("%d/%m"), "resumen": f["resumen"] or "",
             "pesos": f["pesos"] or {}} for f in reversed(filas or [])]


async def _pendientes(variante: str) -> dict[str, float]:
    filas = await db.fetch_all(
        "SELECT activo, peso_objetivo FROM llm_pendientes "
        "WHERE variante = %s AND estado = 'pendiente'", (variante,))
    return {f["activo"]: float(f["peso_objetivo"]) for f in filas or []}


async def _actividad_cartera_1() -> tuple[int, int]:
    """(días que decidió, días en que esa decisión terminó en alguna orden)."""
    r = await db.fetch_one(
        "SELECT COUNT(DISTINCT d.dia) AS dias, COUNT(DISTINCT d.dia) FILTER (WHERE EXISTS "
        "(SELECT 1 FROM llm_trades t WHERE t.decision_id = d.id)) AS con "
        "FROM llm_decisiones d WHERE d.variante = 'deepseek_internet' AND d.estado = 'ok'")
    return (int(r["dias"]), int(r["con"])) if r else (0, 0)


async def registrar(variante: str, dia: date, estado: str, *,
                     res: cerebro_mod.Resultado | None = None, resumen: str | None = None,
                     pesos: dict[str, float] | None = None, saldo: float | None = None,
                     moneda: str | None = None, equity: float | None = None) -> int:
    d = res.decision if res else None
    if d is not None:
        resumen, pesos = d.resumen, d.pesos
    fila = await db.fetch_required(
        "INSERT INTO llm_decisiones (timestamp, dia, variante, estado, modelo, resumen, "
        "pesos, avisos, costo_usd, tokens_entrada, tokens_cache, tokens_salida, rondas, "
        "consultas, duracion_s, saldo_usd, saldo_moneda, equity, error, razonamiento) "
        "VALUES (%s, %s, %s, %s, %s, %s, %s, %s, %s, %s, %s, %s, %s, %s, %s, %s, %s, %s, "
        "%s, %s) RETURNING id",
        (datetime.now(UTC), dia, variante, estado, res.modelo if res else None, resumen,
         Jsonb(pesos) if pesos is not None else None,
         "; ".join(d.avisos) if d and d.avisos else None,
         res.costo_usd if res else 0.0,
         res.tokens_entrada if res else 0, res.tokens_cache if res else 0,
         res.tokens_salida if res else 0, res.rondas if res else 0,
         Jsonb(res.consultas) if res else Jsonb([]),
         res.duracion_s if res else None, saldo, moneda, equity,
         res.error if res else None, res.razonamiento if res else None))
    return int(fila["id"])


async def _registrar_predicciones(decision_id: int, variante: str, d: core.Decision,
                                  info: dict, ahora: datetime) -> None:
    # Una predicción de ETF sin sesión nueva de por medio (sábado, domingo,
    # feriado) se resolvería contra el MISMO cierre que la del último día hábil:
    # sería la misma muestra contada dos o tres veces en el criterio principal.
    # Vale la primera; las repetidas no se guardan.
    sesiones = list({info[c]["ultima_sesion"] for c in d.vistas
                     if core.POR_CLAVE[c].tipo == "etf"})
    ya = await db.fetch_all(
        "SELECT activo, sesion_ref FROM llm_predicciones "
        "WHERE variante = %s AND sesion_ref = ANY(%s)", (variante, sesiones))
    repetidas = {(f["activo"], f["sesion_ref"]) for f in ya or []}
    filas = []
    for c, v in d.vistas.items():
        cripto = core.POR_CLAVE[c].tipo == "cripto"
        sesion = None if cripto else info[c]["ultima_sesion"]
        if (c, sesion) in repetidas:
            continue
        filas.append((decision_id, ahora, variante, c, v.peso, v.prob_sube, v.horizonte,
                      v.tesis, v.cambiaria_si, info[c]["precio"], sesion,
                      ahora + timedelta(hours=24) if cripto else None))
    await db.execute_many(
        "INSERT INTO llm_predicciones (decision_id, timestamp, variante, activo, peso, "
        "prob_sube, horizonte, tesis, cambiaria_si, precio_ref, sesion_ref, vence) "
        "VALUES (%s, %s, %s, %s, %s, %s, %s, %s, %s, %s, %s, %s)", filas)


# ── Datos para el modelo ────────────────────────────────────────────────────

async def _leer_mercado(mercado) -> tuple[dict | None, dict]:
    """Precios e indicadores de los siete. (None, ...) si falta algo: no se decide."""
    precios = await mercado.precios()
    faltan = core.faltantes(precios)
    if faltan:
        log.error("No se decide: falta el precio de %s", faltan)
        return None, precios
    info: dict[str, dict] = {}
    for a in core.ACTIVOS:
        barras = await mercado.barras(a.clave)
        cierres = [b.cierre for b in barras if b.cierre is not None]
        if len(cierres) < 30:
            log.error("No se decide: historia insuficiente de %s (%d días)",
                      a.clave, len(cierres))
            return None, precios
        if a.tipo == "cripto":
            # La vela diaria de hoy está en curso: su "cierre" es el precio de ahora.
            cierres[-1] = precios[a.clave]
        info[a.clave] = {
            "indicadores": core.indicadores(cierres, 365 if a.tipo == "cripto" else 252),
            "ultimos": cierres[-10:], "precio": precios[a.clave],
            # La sesión del último CIERRE, no la de la última barra: Yahoo a veces
            # agrega la del día con el cierre vacío (antes de la apertura, un
            # feriado), y la predicción quedaría atada a una sesión que no cerró.
            "ultima_sesion": next(b.sesion for b in reversed(barras) if b.cierre is not None),
        }
    return info, precios


# ── Las carteras ────────────────────────────────────────────────────────────

async def _ultima_liquidacion(variante: str) -> datetime | None:
    """
    La última liquidación (una fila 'liquidacion' que anota el vigía), si fue
    después de que EMPEZÓ la última decisión buena. Contra el comienzo y no
    contra el timestamp, que se escribe al terminar: una liquidación mientras
    DeepSeek pensaba quedaba antes de la fila y nunca se le contaba.
    """
    r = await db.fetch_one(
        "SELECT MAX(timestamp) AS t FROM llm_decisiones WHERE variante = %s "
        "AND estado = 'liquidacion' AND timestamp > COALESCE((SELECT MAX(timestamp - "
        "make_interval(secs => COALESCE(duracion_s, 0)::double precision)) "
        "FROM llm_decisiones WHERE variante = %s AND estado = 'ok'), '-infinity')",
        (variante, variante))
    return r["t"] if r and r["t"] else None


async def _margen_para_el_modelo(cartera, precios: dict[str, float]) -> dict:
    m = cartera.margen(precios)
    liq = await _ultima_liquidacion(cartera.variante)
    return {"bruta": m.bruta, "deuda": m.deuda, "nivel": m.nivel,
            "apalancamiento": m.apalancamiento, "intereses": cartera.intereses,
            "liquidado": liq.astimezone(core.NUEVA_YORK).strftime("%d/%m a las %H:%M de Nueva York")
            if liq else None}


async def _decidir_llm(variante, ahora, dia, dia_numero, clave, cerebro, cartera,
                       info, precios, abierto, saldo, moneda) -> cerebro_mod.Resultado:
    estado_cartera = {"equity": cartera.equity(precios), "efectivo": cartera.efectivo,
                      "inicial": cartera.inicial, "pesos": cartera.pesos(precios),
                      "pendientes": await _pendientes(variante)}
    margen = await _margen_para_el_modelo(cartera, precios) if cartera.apalancada else None
    mensaje = consigna.mensaje_del_dia(ahora, dia_numero, info, estado_cartera,
                                       await _diario(variante), abierto, margen=margen)
    res = await cerebro.decidir(clave, variante,
                                consigna.instrucciones(variante, ahora, cartera.inicial),
                                mensaje, consigna.herramientas(variante))
    did = await registrar(variante, dia, res.estado, res=res, saldo=saldo, moneda=moneda,
                           equity=estado_cartera["equity"])
    log.info("%s: %s en %.0fs, %d rondas, %d consultas, $%.4f%s", variante, res.estado,
             res.duracion_s, res.rondas, len(res.consultas), res.costo_usd,
             f" — {res.error}" if res.error else "")
    if res.estado == "ok" and res.decision is not None:
        await _registrar_predicciones(did, variante, res.decision, info, ahora)
        # Con el candado: el vigía de la 6 también reemplaza órdenes cuando
        # liquida, y los dos pares UPDATE/INSERT no se pueden intercalar.
        async with cartera.candado:
            await ejecucion.reemplazar_objetivo(variante, res.decision.pesos, did, ahora)
    return res


async def _decidir_azar(dia: date, ahora: datetime, forzar: bool) -> bool:
    rng = core.rng_del_dia(dia)
    dias, con = await _actividad_cartera_1()
    p = core.prob_cambio_azar(con, dias)
    if forzar or rng.random() < p:
        pesos = core.pesos_azar(rng)
        did = await registrar("azar", dia, "ok", pesos=pesos, resumen=(
            "Arranca con una cartera al azar." if forzar else
            f"Cambió la cartera al azar (probabilidad de cambiar hoy: {p:.0%})."))
        await ejecucion.reemplazar_objetivo("azar", pesos, did, ahora)
        return True
    await registrar("azar", dia, "ok",
                     resumen=f"Mantiene la cartera (probabilidad de cambiar hoy: {p:.0%}).")
    return False


async def _arrancar_controles(dia: date, ahora: datetime) -> None:
    pesos = core.pesos_comprar_y_esperar()
    did = await registrar("comprar_y_esperar", dia, "ok", pesos=pesos, resumen=(
        "Compra los siete activos en partes iguales y no los toca nunca más."))
    await ejecucion.reemplazar_objetivo("comprar_y_esperar", pesos, did, ahora)
    await _decidir_azar(dia, ahora, forzar=True)


async def ciclo_diario(cfg: dict, mercado, cerebro, carteras: dict, notifier,
                       ahora: datetime) -> None:
    """Si a alguna cartera le toca decidir, decide. Si no, no hace nada."""
    dia = core.dia_de_decision(ahora)
    t0 = await inicio_del_experimento()
    hoy = await _estado_del_dia(dia)
    nada = (False, 0, 0)
    llm = [v for v in core.VARIANTES_LLM
           if core.toca_decidir(ahora, *hoy.get(v, nada)[:2])]
    azar_toca = (t0 is not None and not hoy.get("azar", nada)[0]
                 and ahora.astimezone(core.NUEVA_YORK).time() >= core.HORA_DECISION)
    if not llm and not azar_toca:
        return

    clave, saldo, moneda = cerebro_mod.leer_clave(), None, None
    tope = float(cfg.get("llm_trader", {}).get("tope_mensual_usd", 5.0))
    gasto = await gasto_del_mes(ahora)
    if llm:
        if clave is None:
            estado = "sin_clave"
        else:
            estado, saldo, moneda = await cerebro.consultar_saldo(clave)
            if estado == "error":
                estado = "ok"      # el endpoint de saldo puede fallar solo: se intenta igual
        if estado == "ok" and gasto >= tope:
            estado = "tope_mensual"
        if estado != "ok":
            nuevos = [v for v in llm if hoy.get(v, nada)[2] == 0]
            for v in nuevos:
                await registrar(v, dia, estado, saldo=saldo, moneda=moneda)
            if nuevos and estado in AVISOS:
                await avisar(notifier, AVISOS[estado])
            llm = []
    if not llm and not azar_toca:
        return

    info, precios = await _leer_mercado(mercado)
    if info is None:
        return       # se reintenta en la vuelta siguiente; un dato que falta no gasta intentos

    resultados: dict[str, cerebro_mod.Resultado] = {}
    if llm:
        abierto = await mercado.wall_street_abierto()
        async with metricas.medir(metricas.CICLO_DURACION, etiqueta="llm"):
            for v in llm:
                if gasto >= tope:
                    await registrar(v, dia, "tope_mensual", saldo=saldo, moneda=moneda)
                    continue
                capital = carteras[v].equity(precios)
                if capital <= 0:
                    # Quebrada: una liquidación que llegó tarde (un salto en la
                    # apertura) la dejó sin capital. Solo le puede pasar a la 6,
                    # pero la regla es de cualquiera: sin capital no hay nada que
                    # decidir, y preguntarle a DeepSeek sería pagar por nada.
                    # Cuenta como decidida del día (_estado_del_dia).
                    await registrar(v, dia, "quebrada", equity=capital)
                    continue
                # Cada cartera cuenta sus días desde SU primera decisión: la 5
                # arrancó nueve días después que la 1 y la 2, y la 6 catorce.
                d0 = await primer_dia(v)
                dia_numero = (dia - d0).days + 1 if d0 else 1
                res = await _decidir_llm(v, ahora, dia, dia_numero, clave, cerebro,
                                         carteras[v], info, precios, abierto, saldo, moneda)
                resultados[v] = res
                gasto += res.costo_usd

    arranca = t0 is None and any(r.estado == "ok" for r in resultados.values())
    azar_cambio = None
    if arranca:
        await _arrancar_controles(dia, ahora)
        azar_cambio = True
    elif azar_toca:
        azar_cambio = await _decidir_azar(dia, ahora, forzar=False)

    if t0 is None and not arranca:
        if resultados:
            errores = "; ".join(f"{v}: {r.error or r.estado}" for v, r in resultados.items())
            log.warning("El experimento no arrancó todavía: %s", errores)
        return

    await ejecucion.ejecutar_pendientes(mercado, carteras, ahora)
    precios = await mercado.precios()
    if not core.faltantes(precios):
        for c in await arrancadas(carteras):
            await c.snapshot(precios)
    await avisar(notifier, mensaje_telegram(dia, resultados, carteras, precios, azar_cambio,
                                             arranca, gasto, tope if resultados else None,
                                             saldo, moneda))


# ── Telegram ────────────────────────────────────────────────────────────────

async def avisar(notifier, texto: str) -> None:
    if not notifier:
        return
    try:
        await notifier.send_message(texto[:4000])
    except Exception as e:
        log.warning("No se pudo avisar por Telegram: %s", e)


def mensaje_telegram(dia: date, resultados: dict, carteras: dict, precios: dict,
                     azar_cambio: bool | None, arranca: bool, gasto: float,
                     tope: float | None, saldo: float | None, moneda: str | None) -> str:
    L = []
    if arranca:
        inicial = next(iter(carteras.values())).inicial if carteras else 0.0
        L += ["🚀 <b>Arrancó el experimento DeepSeek</b>",
              f"Cuatro carteras de ${inicial:,.0f} desde hoy. Las órdenes de ETFs salen "
              "en la próxima apertura de Wall Street.", ""]
    # Con un precio que falta, el activo vale 0 en el cálculo: mostrar ese capital
    # sería avisar una caída que no existió (lo mismo que evita el snapshot).
    faltan = core.faltantes(precios)
    L.append(f"🧠 <b>Decisión del {dia:%d/%m}</b>")
    for v in core.VARIANTES:
        cartera = carteras.get(v)
        cab = f"<b>{html.escape(core.NOMBRES[v])}</b>"
        if cartera is not None and not faltan:
            eq = cartera.equity(precios)
            cab += f": ${eq:,.2f} ({(eq / cartera.inicial - 1) * 100:+.2f}%)"
        L.append(cab)
        r = resultados.get(v)
        if r is not None and r.estado == "ok" and r.decision is not None:
            pesos = " · ".join(f"{c} {p * 100:.0f}" for c, p in r.decision.pesos.items()
                               if abs(p) >= 0.005)
            bruta = sum(abs(p) for p in r.decision.pesos.values())
            efectivo = max(0.0, 1 - bruta) * 100
            L.append(f"   {pesos or 'nada'} · efectivo {efectivo:.0f} (%)"
                     + (" · negativo = corto" if any(p < 0 for p in r.decision.pesos.values())
                        else "")
                     + (f" · expuesta {bruta:.2f} veces" if v in core.CON_APALANCAMIENTO
                        else ""))
            L.append(f"   <i>{html.escape(r.decision.resumen[:350])}</i>")
            if r.consultas:
                L.append(f"   🔎 {len(r.consultas)} búsquedas/lecturas")
        elif r is not None:
            L.append(f"   ⚠️ no decidió ({html.escape(r.estado)}): "
                     f"{html.escape((r.error or '')[:200])}")
        elif v == "azar" and azar_cambio is not None:
            L.append("   cambió la cartera al azar" if azar_cambio else "   mantuvo la cartera")
    if faltan:
        L += ["", f"⚠️ Faltó el precio de {', '.join(faltan)}: el capital se ve en el "
                  "tablero cuando vuelva."]
    if tope is not None:
        L.append("")
        linea = f"💸 Gasto del mes: ${gasto:.2f} de ${tope:.2f}"
        if saldo is not None:
            linea += f" · saldo {saldo:.2f} {moneda or ''}".rstrip()
        L.append(linea)
    return "\n".join(L)
