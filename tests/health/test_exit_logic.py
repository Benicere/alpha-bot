"""
Tests sobre la logica de exit (SL/TP/time) en src/execution/executor.py.

Para no depender de DB ni red, testeamos la decision pura: dado un trade y un
precio, ¿que tipo de cierre corresponde? Esa decision esta hoy enredada en el
metodo async `check_exits`. Este test la abstrae llamando a una funcion helper
que replica la regla.

Si en el refactor (Bloque 2) extraemos la decision a una funcion pura, este test
tendra que apuntar a esa funcion en lugar del helper inline.
"""

from datetime import datetime, timedelta, timezone, UTC

import pytest


def decide_exit(trade: dict, price: float, now: datetime,
                max_hold_hours: float, min_hold_hours: float) -> tuple[str, float] | None:
    """
    Replica la decision de exit del executor, sin I/O.

    Devuelve (reason, fill_price) o None si no corresponde cerrar.

    Esta funcion duplica la logica de executor.check_exits intencionalmente: el test
    es contra esta replica para que no dependa de async/DB. Si la logica del
    executor cambia, este helper tambien.
    """
    hold_hours = (now - trade["entry_time"]).total_seconds() / 3600

    # Stop loss: ejecuta al precio del SL (simula stop order del exchange)
    if trade["side"] == "LONG" and price <= trade["stop_loss"]:
        return ("stop_loss", trade["stop_loss"])
    if trade["side"] == "SHORT" and price >= trade["stop_loss"]:
        return ("stop_loss", trade["stop_loss"])

    # Take profit: solo si paso el min_hold (evita ruido intra-dia)
    if hold_hours >= min_hold_hours:
        if trade["side"] == "LONG" and price >= trade["take_profit"]:
            return ("take_profit", trade["take_profit"])
        if trade["side"] == "SHORT" and price <= trade["take_profit"]:
            return ("take_profit", trade["take_profit"])

    # Time exit: cierra al precio actual (no al SL/TP)
    if hold_hours >= max_hold_hours:
        return ("time_exit", price)

    return None


@pytest.fixture
def long_trade():
    """Trade LONG estandar: entry=$100, SL=$98.5, TP=$108, hace 5 horas."""
    return {
        "side": "LONG",
        "entry_price": 100.0,
        "stop_loss": 98.5,
        "take_profit": 108.0,
        "entry_time": datetime(2026, 5, 1, 10, 0, tzinfo=UTC),
    }


@pytest.fixture
def short_trade():
    """Trade SHORT estandar: entry=$100, SL=$101.5, TP=$92, hace 5 horas."""
    return {
        "side": "SHORT",
        "entry_price": 100.0,
        "stop_loss": 101.5,
        "take_profit": 92.0,
        "entry_time": datetime(2026, 5, 1, 10, 0, tzinfo=UTC),
    }


def _now_after(trade, hours: float) -> datetime:
    """Helper: timestamp `hours` despues del entry del trade."""
    return trade["entry_time"] + timedelta(hours=hours)


def test_long_no_cierra_si_precio_esta_dentro_del_rango(long_trade):
    """Precio en $103 (entre SL y TP), 5h de hold. No corresponde cerrar."""
    now = _now_after(long_trade, 5)
    result = decide_exit(long_trade, price=103.0, now=now,
                         max_hold_hours=24, min_hold_hours=8)
    assert result is None


def test_long_dispara_sl_al_precio_del_sl(long_trade):
    """Precio cae a $98.0 (toca SL en $98.5). Cierre SL al precio de $98.5,
    NO al de mercado ($98.0). Esto simula el stop order del exchange."""
    now = _now_after(long_trade, 5)
    result = decide_exit(long_trade, price=98.0, now=now,
                         max_hold_hours=24, min_hold_hours=8)
    assert result == ("stop_loss", 98.5)


def test_long_dispara_sl_aunque_no_haya_pasado_min_hold(long_trade):
    """SL ignora min_hold — el riesgo no se respeta. Precio cae a SL en h=2."""
    now = _now_after(long_trade, 2)
    result = decide_exit(long_trade, price=98.0, now=now,
                         max_hold_hours=24, min_hold_hours=8)
    assert result == ("stop_loss", 98.5)


def test_long_NO_dispara_tp_antes_del_min_hold(long_trade):
    """Precio sube a $110 (toca TP) pero solo pasaron 4 horas y min_hold=8.
    El TP NO se ejecuta — esa es la proteccion contra ruido intradia."""
    now = _now_after(long_trade, 4)
    result = decide_exit(long_trade, price=110.0, now=now,
                         max_hold_hours=24, min_hold_hours=8)
    assert result is None


def test_long_dispara_tp_despues_del_min_hold(long_trade):
    """Mismo escenario pero h=10 (>= min_hold=8). TP a precio del TP, no del mercado."""
    now = _now_after(long_trade, 10)
    result = decide_exit(long_trade, price=110.0, now=now,
                         max_hold_hours=24, min_hold_hours=8)
    assert result == ("take_profit", 108.0)


def test_long_dispara_time_exit_a_las_24h(long_trade):
    """Precio a $103, hold=24h. Cierre por tiempo, al precio actual ($103)."""
    now = _now_after(long_trade, 24)
    result = decide_exit(long_trade, price=103.0, now=now,
                         max_hold_hours=24, min_hold_hours=8)
    assert result == ("time_exit", 103.0)


def test_short_dispara_sl_si_precio_sube_arriba_del_sl(short_trade):
    """SHORT con SL=$101.5. Si precio sube a $102, dispara SL al precio del SL."""
    now = _now_after(short_trade, 5)
    result = decide_exit(short_trade, price=102.0, now=now,
                         max_hold_hours=24, min_hold_hours=8)
    assert result == ("stop_loss", 101.5)


def test_short_dispara_tp_si_precio_baja_al_tp(short_trade):
    """SHORT con TP=$92. Precio baja a $90 con h=10. TP al precio del TP."""
    now = _now_after(short_trade, 10)
    result = decide_exit(short_trade, price=90.0, now=now,
                         max_hold_hours=24, min_hold_hours=8)
    assert result == ("take_profit", 92.0)


def test_sl_tiene_prioridad_sobre_time_exit(long_trade):
    """Si simultaneamente se cumple SL y max_hold, gana SL (es mas critico)."""
    # h=24 (limite de tiempo) Y precio cayo a SL
    now = _now_after(long_trade, 24)
    result = decide_exit(long_trade, price=98.0, now=now,
                         max_hold_hours=24, min_hold_hours=8)
    assert result[0] == "stop_loss"


def test_tp_tiene_prioridad_sobre_time_exit(long_trade):
    """Si simultaneamente se cumple TP y max_hold, gana TP."""
    now = _now_after(long_trade, 24)
    result = decide_exit(long_trade, price=110.0, now=now,
                         max_hold_hours=24, min_hold_hours=8)
    assert result[0] == "take_profit"
