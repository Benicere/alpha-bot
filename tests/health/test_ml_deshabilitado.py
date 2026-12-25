"""
Tests del módulo de ML, que está DESHABILITADO y aun así importa.

## Por qué testear algo que no se usa

`src/main.py` hace `from src.ml.scorer import SignalScorer` en el import de
arranque, **sin condicionar por config**. Si ese import se rompe, el bot no
levanta — aunque el ML esté apagado hace un año. Un módulo muerto que el bot
importa no es código muerto: es superficie de falla.

Y el proyecto ya sabe cómo se ve eso: el collector estuvo 42 días caído por un
`NameError` que nadie ejecutaba.

## El bug que estos tests destaparon

`build_features_for_signal` tenía un guard que preguntaba por `hasattr(ts,
'hour')` y en la línea siguiente usaba `ts.dayofweek` — que existe en
`pandas.Timestamp` y **no** en `datetime.datetime`. Como la DB devuelve
`datetime`, encender el ML lo habría hecho reventar con `AttributeError`.

Estaba anotado en CLAUDE.md como "bug latente en src/ml/features.py:94" desde
junio y nunca se tocó porque el ML no corre. Se arregló el 09/09/2026, al
escribir este archivo.
"""

from __future__ import annotations

from datetime import UTC, datetime

import pandas as pd
import pytest

from src.ml.features import build_features_for_signal
from src.ml.scorer import SignalScorer


def _datos(symbol="BTC/USDT:USDT"):
    """Funding, velas y OI mínimos pero con la forma que espera el módulo."""
    ahora = pd.Timestamp.now(tz="UTC")
    idx = pd.date_range(end=ahora, periods=200, freq="1h")
    funding = pd.DataFrame({"symbol": symbol, "timestamp": idx,
                            "rate": [0.0001] * 200})
    candles = pd.DataFrame({"symbol": symbol, "timestamp": idx,
                            "open": 100.0, "high": 101.0, "low": 99.0,
                            "close": [100.0 + i * 0.01 for i in range(200)],
                            "volume": 1000.0})
    oi = pd.DataFrame({"symbol": symbol, "timestamp": idx,
                       "oi_notional": [1e6] * 200})
    return funding, candles, oi


# ------------------------------------------------ el bug latente, cerrado ----

def test_acepta_datetime_estandar_no_solo_pandas_timestamp():
    """
    EL bug: la DB devuelve `datetime`, no `pandas.Timestamp`.

    Antes del fix esto reventaba con AttributeError en `ts.dayofweek`.
    """
    funding, candles, oi = _datos()
    señal = {"symbol": "BTC/USDT:USDT", "direction": "LONG", "strength": 8.0,
             "timestamp": datetime.now(UTC)}

    f = build_features_for_signal(señal, funding, candles, oi)
    assert f is not None
    assert 0 <= f["day_of_week"] <= 6
    assert 0 <= f["hour_of_day"] <= 23


def test_pandas_timestamp_sigue_funcionando():
    """El fix no puede romper el camino que ya andaba."""
    funding, candles, oi = _datos()
    señal = {"symbol": "BTC/USDT:USDT", "direction": "LONG", "strength": 8.0,
             "timestamp": pd.Timestamp.now(tz="UTC")}
    f = build_features_for_signal(señal, funding, candles, oi)
    assert f is not None
    assert 0 <= f["day_of_week"] <= 6


def test_las_dos_fuentes_de_fecha_dan_el_MISMO_dia_de_la_semana():
    """
    `dayofweek` (pandas) y `weekday()` (estándar) cuentan igual: lunes = 0.

    Si alguna vez difirieran, el modelo entrenado con una convención estaría
    puntuando con la otra — la familia exacta de los seis bugs del proyecto.
    """
    funding, candles, oi = _datos()
    # El momento tiene que caer DENTRO del rango de las velas: el módulo filtra
    # `timestamp <= ts`, así que una fecha anterior a la serie no deja ni una
    # vela y devuelve None antes de llegar a las features de tiempo.
    momento = candles["timestamp"].iloc[-1].to_pydatetime()

    base = {"symbol": "BTC/USDT:USDT", "direction": "LONG", "strength": 8.0}
    f_dt = build_features_for_signal({**base, "timestamp": momento},
                                     funding, candles, oi)
    f_pd = build_features_for_signal({**base, "timestamp": pd.Timestamp(momento)},
                                     funding, candles, oi)

    assert f_dt["day_of_week"] == f_pd["day_of_week"]
    assert f_dt["hour_of_day"] == f_pd["hour_of_day"]


def test_sin_datos_suficientes_devuelve_None_en_vez_de_features_inventadas():
    """
    Con menos de 24 velas no hay contexto: devuelve None, no ceros.

    Nota sobre el `else` del guard de fechas (los defaults 12 y 3): NO es
    alcanzable en la práctica. Un `timestamp` que no sea comparable con
    datetime64 revienta antes, al filtrar el DataFrame de velas. Se deja porque
    es defensivo y barato, pero no se testea un camino que no existe.
    """
    funding, candles, oi = _datos()
    pocas = candles.head(10)
    señal = {"symbol": "BTC/USDT:USDT", "direction": "LONG", "strength": 8.0,
             "timestamp": datetime.now(UTC)}
    assert build_features_for_signal(señal, funding, pocas, oi) is None


# ------------------------------------------- el scorer con el modelo ausente -

def test_sin_modelo_el_scorer_no_esta_listo():
    """No hay modelo entrenado en el repo: `is_ready` tiene que ser False."""
    assert SignalScorer(model_path=None).is_ready is False


def test_sin_modelo_las_senales_PASAN_en_vez_de_bloquearse():
    """
    Con el ML apagado, el scorer deja pasar todo y avisa.

    Es la decisión correcta y conviene fijarla: si fallara al revés —bloquear
    todo cuando no hay modelo—, activar el import del ML dejaría al bot sin
    operar y el síntoma sería "el bot no abre trades", que es dificilísimo de
    diagnosticar.
    """
    scorer = SignalScorer(model_path=None)
    funding, candles, oi = _datos()
    señal = {"symbol": "BTC/USDT:USDT", "direction": "LONG", "strength": 8.0,
             "timestamp": datetime.now(UTC)}

    r = scorer.score_signal(señal, funding, candles, oi)
    assert r["pass_threshold"] is True
    assert r["score"] is None


def test_filter_signals_sin_modelo_devuelve_todo():
    scorer = SignalScorer(model_path=None)
    funding, candles, oi = _datos()
    señales = [{"symbol": "BTC/USDT:USDT", "direction": "LONG", "strength": s,
                "timestamp": datetime.now(UTC)} for s in (9.0, 5.0, 1.0)]
    assert len(scorer.filter_signals(señales, funding, candles, oi)) == 3


def test_el_import_que_hace_main_no_se_rompe():
    """
    `src/main.py` importa SignalScorer en el arranque, sin condicionar por config.

    Mientras esa línea exista, romper este import deja al bot sin levantar.
    """
    import src.main  # noqa: F401
    assert SignalScorer is not None
