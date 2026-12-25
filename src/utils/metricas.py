"""
Registro de métricas de los SLOs. Definidos en `docs/slos.md`.

## La regla que manda sobre todas las demás

**Medir nunca puede romper lo que se mide.** Si la base está caída, si la tabla
no existe todavía, si alguien renombró una columna — el bot tiene que seguir
decidiendo y operando igual. Una métrica perdida es un dato que falta; un bot
caído por intentar guardar una métrica es un problema de verdad.

Por eso **todo acá está envuelto en try/except que traga y loguea en DEBUG**. Es
la única parte del proyecto donde tragar una excepción es correcto, y por eso se
escribe explícito: en cualquier otro lugar, un `except` silencioso es la bomba
que costó 42 días con el collector zombie.

## Por qué Postgres y no Prometheus

Está justificado en la migración `a6b7c8d9e0f1`. Resumen: este bot genera ~30
muestras diarias; Prometheus es otro contenedor y otra config en un VPS de 961 MB.
Se elige por lo que cuesta mantenerlo, no por lo potente que es.

## Cómo agregar una métrica

1. Agregar la constante acá abajo (el nombre vive en un solo lugar).
2. Llamar a `registrar()` donde corresponda.
3. Si hay que alertar sobre ella, sumarla al healthcheck.

No hace falta migración: la tabla es angosta a propósito.
"""

from __future__ import annotations

import logging
import time
from contextlib import asynccontextmanager

log = logging.getLogger("alpha_bot.metricas")

# Los nombres, en un solo lugar. Un string suelto repetido en tres archivos es
# como se termina con "ciclo_duracion" y "ciclo_duracion_s" midiendo lo mismo.
CICLO_DURACION = "ciclo_duracion_s"       # SLO-1: cuánto tarda decidir
BINANCE_LATENCIA = "binance_latencia_s"   # SLO-4: cuánto tarda Binance
BINANCE_ERROR = "binance_error"           # SLO-4: 1 por llamada fallida
BINANCE_OK = "binance_ok"                 # SLO-4: 1 por llamada exitosa
MEMORIA_RSS_MB = "memoria_rss_mb"         # SLO-3: cuánta RAM usa el proceso


async def registrar(metrica: str, valor: float, etiqueta: str | None = None,
                    is_paper: bool = True) -> None:
    """
    Guarda una muestra. **Nunca levanta**: si falla, se pierde el dato y ya.

    El import de `db` va adentro a propósito: así este módulo se puede importar
    desde cualquier lado sin arrastrar la conexión, y un test que no use base no
    necesita mockear nada.
    """
    try:
        from src import db

        await db.execute(
            "INSERT INTO slo_samples (metrica, valor, etiqueta, is_paper)"
            " VALUES (%s, %s, %s, %s)",
            (metrica, float(valor), etiqueta, is_paper),
        )
    except Exception as e:
        # DEBUG y no WARNING: si la base está caída, el bot ya tiene problemas
        # más ruidosos que este. No hace falta llenar el log dos veces.
        log.debug("No se pudo registrar la métrica %s: %s", metrica, e)


@asynccontextmanager
async def medir(metrica: str, etiqueta: str | None = None,
                is_paper: bool = True):
    """
    Mide cuánto tarda un bloque y lo registra al salir.

    Registra igual si el bloque falla —el tiempo hasta el error también es
    información— y **deja pasar la excepción**: medir no cambia el flujo.

        async with medir(CICLO_DURACION):
            await trend_cycle(...)
    """
    t0 = time.monotonic()
    try:
        yield
    finally:
        try:
            await registrar(metrica, time.monotonic() - t0, etiqueta, is_paper)
        except Exception as e:                       # cinturón y tiradores
            log.debug("No se pudo registrar la duración de %s: %s", metrica, e)


async def registrar_llamada_externa(nombre: str, ok: bool, segundos: float,
                                    is_paper: bool = True) -> None:
    """
    Registra una llamada a Binance: si anduvo y cuánto tardó.

    Las dos cosas van juntas porque la pregunta operativa es una sola: *¿el
    exchange está respondiendo?* Una tasa de error del 0% con latencia de 30
    segundos es tan mala como un 50% de fallas.
    """
    await registrar(BINANCE_OK if ok else BINANCE_ERROR, 1.0, nombre, is_paper)
    await registrar(BINANCE_LATENCIA, segundos, nombre, is_paper)


def memoria_rss_mb() -> float | None:
    """
    Cuánta RAM usa este proceso, en MB. `None` si no se puede saber.

    Lee `/proc/self/statm` en Linux (el VPS) sin dependencias nuevas: agregar
    `psutil` por un número que el kernel ya expone sería sumar una dependencia
    al bot vivo a cambio de nada. En Windows devuelve None y el SLO no aplica.
    """
    try:
        with open("/proc/self/statm") as f:
            paginas_residentes = int(f.read().split()[1])
        return paginas_residentes * 4096 / (1024 * 1024)   # páginas de 4 KB
    except Exception:
        return None
