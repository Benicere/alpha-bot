"""
Manejo de graceful shutdown via archivo `STOP`.

Si en la raiz del proyecto existe un archivo llamado STOP, el bot interpreta que
el operador pidio un apagado limpio: terminar de gestionar las posiciones abiertas
hasta que cierren naturalmente (por SL/TP/time), no abrir ninguna nueva, y
apagarse cuando todas hayan cerrado.

Esta semantica vive separada del flujo principal porque es una decision operativa
(humano que decide), no una decision del algoritmo de trading.
"""

import logging
import os

log = logging.getLogger("alpha_bot.shutdown")

# Path absoluto: la raiz del proyecto es el padre de src/
STOP_FILE = os.path.join(
    os.path.dirname(os.path.dirname(os.path.abspath(__file__))),
    "STOP",
)


def is_graceful_stop_requested() -> bool:
    """¿Existe el archivo STOP en la raiz?"""
    return os.path.exists(STOP_FILE)


def clear_stop_file() -> None:
    """Borra el archivo STOP. Se llama al final del shutdown limpio."""
    if os.path.exists(STOP_FILE):
        os.remove(STOP_FILE)
        log.info("STOP file removed")
