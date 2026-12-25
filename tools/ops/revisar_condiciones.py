"""
Revisor de condiciones: ¿DeepSeek hace lo que escribe? (pestaña Coherencia del 3010)

POR QUÉ EXISTE (21/11/2026): cada día, cada cartera de DeepSeek escribe para cada
activo qué la haría cambiar de idea ("cambiaría si"), y nadie lo revisaba. Este
script toma cada predicción que ya tiene una siguiente sobre el mismo activo,
le pregunta a un revisor si la condición se cumplió en el medio, y guarda la
respuesta con lo que la cartera hizo de verdad. La lógica pura (y por qué el
revisor no ve qué hizo la cartera) está en condiciones.py.

LO QUE NO TOCA: lee llm_predicciones y escribe solo llm_condiciones. Ninguna
cartera lee esa tabla: lo que se concluye acá no vuelve nunca a DeepSeek, ni a su
memoria ni a su consigna. EXP-04, 05 y 06 quedan como estaban.

LA PLATA: usa la misma cuenta de DeepSeek que el experimento, que es lo primero.
Por eso tiene tope mensual propio (TOPE_MENSUAL_USD, se cuenta en llm_condiciones,
no en llm_decisiones) y un piso de saldo: con la cuenta debajo del piso no gasta
nada. Medido el 21/11/2026: US$ 0,002 a 0,004 por decisión revisada (la cartera
con internet escribe más), cuatro por día: ~US$ 0,40 por mes.

Corre por cron en el VPS, una vez por día, después de las decisiones. Es idempotente:
lo que ya está revisado no se vuelve a revisar, y lo que falta se agarra al otro día.

Uso:
  .venv/bin/python -m tools.ops.revisar_condiciones            # revisa lo pendiente
  .venv/bin/python -m tools.ops.revisar_condiciones --report   # solo cuenta, no gasta
"""

from src.utils.compat import patch_event_loop
patch_event_loop()

import argparse
import asyncio
import json
import logging
import sys
from collections import defaultdict
from datetime import UTC, datetime

from src import db
from src.config import load_config
from src.llm_trader import core
from src.llm_trader.cerebro import Cerebro, ErrorDeepSeek, leer_clave
from tools.ops import condiciones as cond

log = logging.getLogger("alpha_bot.revisar_condiciones")

TOPE_MENSUAL_USD = 1.00
MAX_DECISIONES_POR_CORRIDA = 60  # alcanza para ponerse al día de dos semanas
MAX_RONDAS = 3                   # una respuesta y hasta dos correcciones
# El modelo razona antes de contestar, y ese razonamiento cuenta para el tope. Con
# 4.000 la decisión del 02/11 (siete activos) se quedó pensando tres veces seguidas
# sin llegar a contestar. Es el mismo tope que usa el trader.
MAX_TOKENS = core.MAX_TOKENS

# Cada predicción con la siguiente de la misma cartera y el mismo activo, que todavía
# no se revisó. El precio de "después" es el de la decisión siguiente (su precio_ref),
# no el que resolvió la predicción de mañana: si la cartera se saltea un día, la
# condición se juzga sobre el mismo tramo que el cambio de peso (revisión 01/12/2026).
PENDIENTES = """
WITH s AS (
    SELECT p.*, LEAD(p.id) OVER (PARTITION BY p.variante, p.activo
                                 ORDER BY p.timestamp) AS siguiente_id
    FROM llm_predicciones p
)
SELECT s.id, s.siguiente_id, s.decision_id, s.variante, s.activo, s.timestamp,
       s.peso, s.tesis, s.cambiaria_si, s.precio_ref,
       n.precio_ref AS precio_despues, n.peso AS peso_despues
FROM s JOIN llm_predicciones n ON n.id = s.siguiente_id
WHERE NOT EXISTS (SELECT 1 FROM llm_condiciones c WHERE c.prediccion_id = s.id)
ORDER BY s.timestamp
"""

# Con estos errores no tiene sentido seguir ni marcar nada: es la cuenta, no la decisión.
ERRORES_DE_LA_CUENTA = ("clave_invalida", "sin_saldo")

INSERTAR = """
INSERT INTO llm_condiciones (prediccion_id, siguiente_id, variante, activo, dia,
    peso_antes, peso_despues, cambio_precio, cambio, se_cumplio, rama, direccion,
    actuo, explicacion, modelo, costo_usd)
VALUES (%s, %s, %s, %s, %s, %s, %s, %s, %s, %s, %s, %s, %s, %s, %s, %s)
ON CONFLICT (prediccion_id) DO NOTHING
"""


async def pendientes() -> dict[int, list[cond.Caso]]:
    """Los casos sin revisar, agrupados por decisión (una pregunta por decisión)."""
    grupos: dict[int, list] = defaultdict(list)
    for f in await db.fetch_all(PENDIENTES) or []:
        grupos[f["decision_id"]].append(cond.Caso(
            prediccion_id=f["id"], siguiente_id=f["siguiente_id"], variante=f["variante"],
            activo=f["activo"], dia=f["timestamp"].astimezone(core.NUEVA_YORK).date(),
            peso_antes=float(f["peso"]), peso_despues=float(f["peso_despues"]),
            tesis=f["tesis"] or "", cambiaria_si=f["cambiaria_si"] or "",
            precio_antes=float(f["precio_ref"]), precio_despues=float(f["precio_despues"])))
    return grupos


async def gasto_del_mes() -> float:
    inicio = datetime.now(UTC).replace(day=1, hour=0, minute=0, second=0, microsecond=0)
    r = await db.fetch_one(
        "SELECT COALESCE(SUM(costo_usd), 0) AS g FROM llm_condiciones WHERE created_at >= %s",
        (inicio,))
    return float(r["g"]) if r else 0.0


async def preguntar(cerebro: Cerebro, clave: str, casos: list[cond.Caso]
                    ) -> tuple[dict[str, dict] | None, float, str | None, ErrorDeepSeek | None]:
    """
    (revisiones por activo o None si no contestó bien, costo, modelo, error).

    No levanta ErrorDeepSeek: lo devuelve junto con lo que ya se gastó en las rondas
    anteriores, para que ese gasto se anote y cuente para el tope del mes.
    """
    activos = [c.activo for c in casos]
    mensajes: list[dict] = [{"role": "system", "content": cond.SISTEMA},
                            {"role": "user", "content": cond.armar_mensaje(casos)}]
    costo, modelo = 0.0, None
    for _ in range(MAX_RONDAS):
        try:
            datos = await cerebro.chat(clave, {"model": core.MODELO, "messages": mensajes,
                                               "tools": [cond.HERRAMIENTA],
                                               "max_tokens": MAX_TOKENS})
        except ErrorDeepSeek as e:
            return None, costo, modelo, e
        costo += core.costo_tokens(datos.get("usage") or {}, cerebro.precios,
                                   core.es_hora_pico(datetime.now(UTC)))
        modelo = datos.get("model") or modelo
        msg = ((datos.get("choices") or [{}])[0]).get("message") or {}
        # Vuelve completo, razonamiento incluido: sin eso la API contesta 400.
        asistente = {"role": "assistant", "content": msg.get("content") or ""}
        if msg.get("reasoning_content"):
            asistente["reasoning_content"] = msg["reasoning_content"]
        if msg.get("tool_calls"):
            asistente["tool_calls"] = msg["tool_calls"]
        mensajes.append(asistente)
        llamadas = msg.get("tool_calls") or []
        if not llamadas:
            mensajes.append({"role": "user", "content": "Terminá llamando a registrar_revision."})
            continue
        for llamada in llamadas:
            try:
                args = json.loads((llamada.get("function") or {}).get("arguments") or "{}")
            except ValueError:
                args = None
            if not isinstance(args, dict):
                salida = "ERROR: los argumentos no son un objeto JSON válido."
            else:
                limpio, errores = cond.validar(args, activos)
                if not errores:
                    return limpio, costo, modelo, None
                salida = "ERROR: " + "; ".join(errores[:6]) + ". Corregilo y volvé a llamar."
            mensajes.append({"role": "tool", "tool_call_id": llamada.get("id"),
                             "content": salida})
    return None, costo, modelo, None


async def guardar(casos: list[cond.Caso], rev: dict[str, dict],
                  costo: float, modelo: str | None) -> None:
    por_fila = costo / len(casos)
    filas = []
    for caso in casos:
        r = rev[caso.activo]
        filas.append((caso.prediccion_id, caso.siguiente_id, caso.variante, caso.activo, caso.dia,
                      caso.peso_antes, caso.peso_despues, caso.cambio_precio,
                      cond.cambio(caso.cambio_peso), r["se_cumplio"], r["rama"] or None,
                      r["direccion"], cond.actuo(r["se_cumplio"], r["direccion"],
                                                  caso.cambio_peso),
                      r["explicacion"], modelo, por_fila))
    await db.execute_many(INSERTAR, filas)


async def run(solo_reporte: bool) -> int:
    cfg = load_config()
    await db.init_pool(cfg)
    try:
        grupos = await pendientes()
        n = sum(len(g) for g in grupos.values())
        print(f"Pendientes: {n} condiciones en {len(grupos)} decisiones.")
        if solo_reporte or not grupos:
            return 0
        gastado = await gasto_del_mes()
        if gastado >= TOPE_MENSUAL_USD:
            print(f"Tope del mes alcanzado (US$ {gastado:.3f}): no se revisa nada hasta el 1°.")
            return 0
        clave = leer_clave()
        if not clave:
            print("Sin DEEPSEEK_API_KEY en el .env: no se revisa nada.")
            return 1
        piso = float(cfg["deepseek"]["piso_saldo_usd"])   # el mismo que el chat de la maqueta
        cerebro = Cerebro(cfg.get("deepseek", {}).get("precios", {}))
        await cerebro.init()
        try:
            estado, saldo, moneda = await cerebro.consultar_saldo(clave)
            # Solo un saldo en dólares se compara con el piso: 30 yuanes no son US$ 30.
            if estado != "ok" or moneda != "USD" or saldo is None or saldo < piso:
                print(f"Saldo de DeepSeek {saldo} {moneda or ''} ({estado}): debajo del piso "
                      f"de US$ {piso:.0f}, no se gasta. La cuenta es del experimento.")
                return 0
            hechas = 0
            for decision_id in sorted(grupos)[:MAX_DECISIONES_POR_CORRIDA]:
                casos = grupos[decision_id]
                rev, costo, modelo, error = await preguntar(cerebro, clave, casos)
                if error is not None and error.estado in ERRORES_DE_LA_CUENTA:
                    print(f"DeepSeek: {error.estado} ({error}). Se sigue mañana.")
                    break
                gastado += costo
                if error is not None:
                    # Un error que no es de la cuenta se anota como "no se sabe" para
                    # ESTA decisión (con lo que ya costó) y se corta por hoy. Así una
                    # decisión que DeepSeek rechaza siempre no traba a las demás, y
                    # una caída de la API no marca más que una.
                    log.warning("Decisión %s: DeepSeek falló (%s, US$ %.4f). Queda como "
                                "'no se sabe' y se sigue mañana.", decision_id, error, costo)
                    rev = cond.sin_respuesta([c.activo for c in casos],
                                             f"DeepSeek falló ({str(error)[:150]})")
                elif rev is None:
                    log.warning("Decisión %s: el revisor no contestó bien en %s rondas "
                                "(US$ %.4f). Queda como 'no se sabe'.",
                                decision_id, MAX_RONDAS, costo)
                    rev = cond.sin_respuesta([c.activo for c in casos],
                                             f"no contestó bien en {MAX_RONDAS} intentos")
                await guardar(casos, rev, costo, modelo)
                hechas += 1
                if error is not None:
                    break
                if gastado >= TOPE_MENSUAL_USD:
                    print(f"Se llegó al tope del mes (US$ {gastado:.3f}).")
                    break
            print(f"Revisadas: {hechas} decisiones. Gastado este mes: US$ {gastado:.4f}.")
        finally:
            await cerebro.close()
    finally:
        await db.close_pool()
    return 0


def main() -> int:
    if hasattr(sys.stdout, "reconfigure"):
        sys.stdout.reconfigure(errors="replace")
    ap = argparse.ArgumentParser(description="¿DeepSeek hace lo que escribe?")
    ap.add_argument("--report", action="store_true", help="solo cuenta lo pendiente, no gasta")
    args = ap.parse_args()
    logging.basicConfig(level=logging.INFO, format="%(asctime)s %(levelname)s %(message)s")
    return asyncio.run(run(args.report))


if __name__ == "__main__":
    sys.exit(main())
