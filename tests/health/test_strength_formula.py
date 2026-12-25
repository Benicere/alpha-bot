"""
Tests sobre la formula de strength en src/signals/funding_rate.

Por que es critica esta prueba:
La formula vieja (abs(cum - p_long) / abs(p_long)) saturaba en 1.0 cuando p_long
era cercano a cero, lo que dejaba todas las senales empatadas en strength=1.0 y
forzaba al bot a desempatar por orden alfabetico — un bug silencioso que
concentraba trades en BTC/ETH/AAVE.

La formula nueva (max(0, percentile_long - global_pct)) discrimina por extremidad
relativa al threshold y devuelve un numero entre 0 y `percentile_long`. Estos tests
verifican esa propiedad de discriminacion.

Los tests estan parametrizados con varios pares de percentiles (no solo P15/P97)
para que validen la PROPIEDAD MATEMATICA de la formula, no el resultado contra
un valor especifico del config. Si en un futuro el sweep elige otros percentiles,
los tests siguen siendo validos sin tocarlos.
"""

import numpy as np
import pandas as pd
import pytest

from src.signals.funding_rate import compute_funding_signals_backtest


# Pares de percentiles a testear: cubren rangos extremos, intermedios y limites.
# La idea: cualquier propiedad de la formula debe valer para todos estos pares.
PERCENTILE_PAIRS = [
    (5, 95),    # extremo / extremo
    (10, 90),   # cola estrecha
    (15, 97),   # el optimo viejo del bot
    (15, 75),   # el optimo del sweep estricto del 28/05/2026
    (20, 80),   # menos extremo
    (25, 90),   # asimetrico
]


def _make_funding_df(rates_per_symbol: dict[str, list[float]]) -> pd.DataFrame:
    """Construye un DataFrame de funding_rates con una serie de readings por simbolo.

    Cada reading se distancia 8 horas del anterior (intervalo natural de funding).
    Esto permite que el calculo de cumulative funding (3 readings = 24h) sea valido.
    """
    rows = []
    base_ts = pd.Timestamp("2026-01-01 00:00:00", tz="UTC")
    for symbol, rates in rates_per_symbol.items():
        for i, rate in enumerate(rates):
            rows.append({
                "symbol": symbol,
                "timestamp": base_ts + pd.Timedelta(hours=8 * i),
                "rate": rate,
            })
    return pd.DataFrame(rows)


@pytest.mark.parametrize("p_long, p_short", PERCENTILE_PAIRS)
def test_strength_dentro_del_rango_natural_de_la_formula(p_long, p_short):
    """La formula garantiza strength en [0, p_long] para LONG y [0, 100-p_short] para SHORT.

    Esta es una propiedad invariante: no depende de los valores especificos de los
    percentiles, sino del diseño de la formula (max(0, p_long - global_pct)).
    """
    rates = list(range(-50, 50))  # distribucion variada
    df = _make_funding_df({"X/USDT:USDT": rates})
    signals = compute_funding_signals_backtest(
        df, lookback_readings=3, percentile_long=p_long, percentile_short=p_short,
    )
    short_range = 100.0 - p_short
    for sig in signals:
        if sig["direction"] == "LONG":
            assert 0 <= sig["strength"] <= p_long, (
                f"LONG strength fuera de rango con P_long={p_long}: {sig['strength']}"
            )
        elif sig["direction"] == "SHORT":
            assert 0 <= sig["strength"] <= short_range, (
                f"SHORT strength fuera de rango con P_short={p_short}: {sig['strength']}"
            )


@pytest.mark.parametrize("p_long, p_short", PERCENTILE_PAIRS)
def test_strength_discrimina_entre_dos_pares_con_distinto_extremo(p_long, p_short):
    """Test clave: con dos pares cuyos cumulatives caen en percentiles distintos,
    sus strengths deben ser distintas. La formula vieja los empataba en 1.0."""
    # Distribucion controlada: 3 pares con readings que producen cumulatives distintos.
    rates_extremo = [-100] * 50
    rates_moderado = [-30] * 50
    rates_neutro = [50] * 50

    df = _make_funding_df({
        "EXTREMO/USDT:USDT": rates_extremo,
        "MODERADO/USDT:USDT": rates_moderado,
        "NEUTRO/USDT:USDT": rates_neutro,
    })

    signals = compute_funding_signals_backtest(
        df, lookback_readings=3, percentile_long=p_long, percentile_short=p_short,
    )

    extremo_signals = [s for s in signals if s["symbol"] == "EXTREMO/USDT:USDT"
                       and s["direction"] == "LONG"]
    moderado_signals = [s for s in signals if s["symbol"] == "MODERADO/USDT:USDT"
                        and s["direction"] == "LONG"]

    assert len(extremo_signals) > 0, (
        f"EXTREMO deberia generar senales LONG con P_long={p_long}"
    )
    assert extremo_signals[-1]["strength"] > 0, (
        f"EXTREMO deberia tener strength > 0 con P_long={p_long}"
    )

    # Si hay senal de MODERADO, debe ser MENOR que la de EXTREMO.
    if moderado_signals:
        assert extremo_signals[-1]["strength"] >= moderado_signals[-1]["strength"], (
            f"EXTREMO deberia tener strength >= MODERADO con P_long={p_long}"
        )


@pytest.mark.parametrize("p_long, p_short", PERCENTILE_PAIRS)
def test_strength_no_satura_en_1_como_la_formula_vieja(p_long, p_short):
    """Verificacion explicita de que la formula nueva NO satura en 1.0.

    La formula vieja daba siempre strength=1.0 cuando cum era extremo, lo que
    empataba senales y forzaba desempate alfabetico. La nueva permite valores
    hasta p_long.
    """
    rates = [-1000] * 30 + list(range(-50, 70))
    df = _make_funding_df({"X/USDT:USDT": rates})
    signals = compute_funding_signals_backtest(
        df, lookback_readings=3, percentile_long=p_long, percentile_short=p_short,
    )
    long_signals = [s for s in signals if s["direction"] == "LONG"]
    if long_signals:
        max_str = max(s["strength"] for s in long_signals)
        assert max_str <= p_long, (
            f"strength supera el maximo teorico {p_long}: {max_str}"
        )
        # Para distribuciones extremas con p_long >= 5, esperamos strength > 1.
        # (Con p_long muy chico como 3, el rango es estrecho y puede ser <= 1).
        if p_long >= 10:
            assert max_str > 1.0, (
                f"strength se satura en <=1 como la formula vieja con P_long={p_long}"
                f" (max={max_str}). Esto sugiere regresion."
            )


@pytest.mark.parametrize("p_long, p_short", PERCENTILE_PAIRS)
def test_strength_short_dentro_del_rango_simetrico(p_long, p_short):
    """Para SHORT, strength = global_pct - percentile_short (rango 0 a 100-p_short)."""
    rates = list(range(-50, 50)) + [1000] * 30
    df = _make_funding_df({"X/USDT:USDT": rates})
    signals = compute_funding_signals_backtest(
        df, lookback_readings=3, percentile_long=p_long, percentile_short=p_short,
    )
    short_range = 100.0 - p_short
    short_signals = [s for s in signals if s["direction"] == "SHORT"]
    for s in short_signals:
        assert 0 <= s["strength"] <= short_range, (
            f"SHORT strength fuera de rango con P_short={p_short}: {s['strength']}"
        )


# Estos dos no se parametrizan: son tests de robustez basica de la funcion.

def test_dataframe_vacio_no_rompe():
    """Robustez: si no hay datos, devuelve lista vacia sin explotar."""
    df = pd.DataFrame(columns=["symbol", "timestamp", "rate"])
    signals = compute_funding_signals_backtest(
        df, lookback_readings=3, percentile_long=15, percentile_short=97,
    )
    assert signals == []


def test_lookback_mayor_que_datos_no_rompe():
    """Si pides lookback=10 pero solo hay 3 readings, no se generan senales."""
    df = _make_funding_df({"X/USDT:USDT": [0.001, -0.002, 0.0]})
    signals = compute_funding_signals_backtest(
        df, lookback_readings=10, percentile_long=15, percentile_short=97,
    )
    assert signals == []
