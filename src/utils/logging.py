"""
Configuracion de logging para Alpha Bot.

Soporta dos formatos:
- "text" (default): formato legible para humanos, como antes.
- "json": una linea JSON por log, util para queries con `jq` y para enviar
  a Loki/Elasticsearch en el futuro.

El formato se elige con el parametro `fmt` de setup_logging, que tipicamente
viene del config (config/user.yaml > logging.format). Si no se define, default
es "text" (retrocompatible con el comportamiento anterior a Fase 2).

Cualquier log.info/warning/error/etc preserva la API original. Para agregar
campos al JSON, usar `log.info("msg", extra={"symbol": "BTC", "component": "x"})`.
"""

from __future__ import annotations

import json
import logging
import sys
from datetime import datetime, UTC
from pathlib import Path


# Campos estandar de LogRecord que NO queremos exponer como "campos custom"
# del usuario. Si alguien hace log.info("x", extra={"symbol": "BTC"}),
# `symbol` se agrega al JSON; el resto de los atributos del record (que son
# de Python) no.
_STANDARD_LOGRECORD_ATTRS = {
    "name", "msg", "args", "levelname", "levelno", "pathname", "filename",
    "module", "exc_info", "exc_text", "stack_info", "lineno", "funcName",
    "created", "msecs", "relativeCreated", "thread", "threadName",
    "processName", "process", "message", "asctime", "taskName",
}


class JsonFormatter(logging.Formatter):
    """Formatter que emite una linea JSON por log. UTC ISO timestamps."""

    def format(self, record: logging.LogRecord) -> str:
        # Campos base
        payload: dict = {
            "ts": datetime.fromtimestamp(record.created, tz=UTC).isoformat(),
            "level": record.levelname,
            "logger": record.name,
            "message": record.getMessage(),
        }

        # Excepcion si la hay
        if record.exc_info:
            payload["exception"] = self.formatException(record.exc_info)

        # Campos extra que el usuario paso via `extra={...}`
        for key, value in record.__dict__.items():
            if key in _STANDARD_LOGRECORD_ATTRS or key.startswith("_"):
                continue
            # Serializar lo no-JSON como str para evitar TypeError en json.dumps
            try:
                json.dumps(value)
                payload[key] = value
            except (TypeError, ValueError):
                payload[key] = str(value)

        return json.dumps(payload, ensure_ascii=False)


def setup_logging(
    level: str = "INFO",
    log_file: str | None = None,
    fmt: str = "text",
) -> logging.Logger:
    """
    Configura el logger raiz 'alpha_bot'.

    Args:
        level: 'DEBUG', 'INFO', 'WARNING', 'ERROR', 'CRITICAL'.
        log_file: path al archivo de log; si None, solo stdout.
        fmt: 'text' (default, legible) o 'json' (estructurado).

    Idempotente: si se llama dos veces, no duplica handlers.
    """
    logger = logging.getLogger("alpha_bot")
    logger.setLevel(getattr(logging, level.upper(), logging.INFO))

    # Limpiar handlers previos para que llamadas repetidas no dupliquen output
    # (caso: tests que setup_logging multiples veces, o scripts que importan
    # main y luego setup_logging por su cuenta).
    for h in list(logger.handlers):
        logger.removeHandler(h)

    formatter = _make_formatter(fmt)

    console = logging.StreamHandler(sys.stdout)
    console.setFormatter(formatter)
    logger.addHandler(console)

    if log_file:
        path = Path(log_file)
        path.parent.mkdir(parents=True, exist_ok=True)
        fh = logging.FileHandler(path, encoding="utf-8")
        fh.setFormatter(formatter)
        logger.addHandler(fh)

    return logger


def _make_formatter(fmt: str) -> logging.Formatter:
    """Crea el formatter segun el modo elegido."""
    if fmt == "json":
        return JsonFormatter()
    if fmt == "text":
        return logging.Formatter(
            "%(asctime)s | %(levelname)-8s | %(name)s | %(message)s",
            datefmt="%Y-%m-%d %H:%M:%S",
        )
    raise ValueError(
        f"Formato de log invalido: {fmt!r}. Valores validos: 'text', 'json'."
    )
