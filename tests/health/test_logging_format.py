"""
Tests del modulo src/utils/logging.py — formato text y json.

Garantiza que:
- El formato 'text' default no cambio (retrocompatible).
- El formato 'json' produce JSON valido con los campos esperados.
- Los campos pasados via extra={} terminan en el JSON.
- Excepciones aparecen serializadas.
- Setup_logging es idempotente (no duplica handlers).
"""

import io
import json
import logging
from pathlib import Path

import pytest

from src.utils.logging import JsonFormatter, setup_logging
from datetime import UTC


# -- JsonFormatter standalone -------------------------------------------------

def _make_record(message: str, level: int = logging.INFO,
                 extra: dict | None = None) -> logging.LogRecord:
    """Helper: construye un LogRecord simulando log.info(message, extra=...)."""
    logger = logging.getLogger("test_json_format")
    record = logger.makeRecord(
        name="alpha_bot.test", level=level, fn="test.py", lno=1,
        msg=message, args=(), exc_info=None,
    )
    if extra:
        for k, v in extra.items():
            setattr(record, k, v)
    return record


def test_json_formatter_produces_valid_json():
    rec = _make_record("hello world")
    output = JsonFormatter().format(rec)
    parsed = json.loads(output)  # No debe tirar
    assert parsed["message"] == "hello world"
    assert parsed["level"] == "INFO"
    assert parsed["logger"] == "alpha_bot.test"
    assert "ts" in parsed


def test_json_formatter_includes_extra_fields():
    rec = _make_record("trade opened", extra={"symbol": "BTC/USDT:USDT", "side": "LONG"})
    parsed = json.loads(JsonFormatter().format(rec))
    assert parsed["symbol"] == "BTC/USDT:USDT"
    assert parsed["side"] == "LONG"


def test_json_formatter_handles_non_serializable_extra():
    """Si pasas algo que no es JSON-friendly (ej. datetime), debe convertirlo a str."""
    from datetime import datetime, timezone
    rec = _make_record("test", extra={"when": datetime(2026, 5, 27, tzinfo=UTC)})
    parsed = json.loads(JsonFormatter().format(rec))
    assert "2026-05-27" in parsed["when"]  # serializado como str ISO


def test_json_formatter_serializes_exceptions():
    try:
        raise ValueError("oops")
    except ValueError:
        import sys
        logger = logging.getLogger("test_json_format")
        record = logger.makeRecord(
            name="alpha_bot.test", level=logging.ERROR, fn="x", lno=1,
            msg="failed", args=(), exc_info=sys.exc_info(),
        )

    parsed = json.loads(JsonFormatter().format(record))
    assert parsed["level"] == "ERROR"
    assert "ValueError: oops" in parsed.get("exception", "")


def test_json_formatter_does_not_leak_internal_logrecord_attrs():
    """Campos estandar de LogRecord (pathname, funcName, etc) NO deben aparecer."""
    rec = _make_record("hello")
    parsed = json.loads(JsonFormatter().format(rec))
    forbidden = {"pathname", "funcName", "lineno", "module", "msecs", "thread"}
    leaked = forbidden & set(parsed.keys())
    assert not leaked, f"Campos de LogRecord se filtraron al JSON: {leaked}"


# -- setup_logging integration -----------------------------------------------

def test_setup_logging_default_format_is_text(tmp_path):
    """Sin pasar fmt, debe usar el formato legible (retrocompatibilidad)."""
    log_file = tmp_path / "test.log"
    logger = setup_logging(level="INFO", log_file=str(log_file))
    logger.info("test message")
    content = log_file.read_text(encoding="utf-8")
    # Formato text tiene pipes; JSON empieza con '{'
    assert " | INFO" in content
    assert not content.lstrip().startswith("{")


def test_setup_logging_json_format(tmp_path):
    log_file = tmp_path / "test.log"
    logger = setup_logging(level="INFO", log_file=str(log_file), fmt="json")
    logger.info("test json message", extra={"symbol": "BTC"})
    content = log_file.read_text(encoding="utf-8").strip()
    # Cada linea debe ser JSON parseable
    parsed = json.loads(content)
    assert parsed["message"] == "test json message"
    assert parsed["symbol"] == "BTC"


def test_setup_logging_invalid_format_raises(tmp_path):
    with pytest.raises(ValueError, match="Formato de log invalido"):
        setup_logging(level="INFO", fmt="xml")


def test_setup_logging_is_idempotent(tmp_path):
    """Llamar setup_logging dos veces no debe duplicar handlers (logs duplicados)."""
    log_file = tmp_path / "test.log"
    setup_logging(level="INFO", log_file=str(log_file))
    setup_logging(level="INFO", log_file=str(log_file))
    logger = logging.getLogger("alpha_bot")
    logger.info("once")
    content = log_file.read_text(encoding="utf-8")
    # Si los handlers se duplicaron, "once" aparecera 2 veces. Debe ser solo 1.
    assert content.count("once") == 1
