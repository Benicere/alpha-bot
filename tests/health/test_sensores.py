"""
Tests de los tres sensores de contexto de mercado (`src/sensors/`).

Los sensores son **informativos, no actuadores**: no cambian lo que hace el bot,
mandan avisos por Telegram para que el dueño sepa si una racha mala es macro y
no un bug. Su valor es psicológico y operativo, y por eso mismo una falla es
silenciosa: si dejan de avisar, nada se rompe visiblemente — simplemente el
operador deja de enterarse, que es la peor forma de fallar en este proyecto (42
días de collector caído, un `status.py` roto sin que nadie lo notara).

Los tres tienen su lógica en funciones PURAS (`compute_regime`,
`compute_market_skew`, `parse_rss_events`, `filter_relevant`), que es lo que se
prueba acá: sin red, sin base de datos, deterministas.
"""

from __future__ import annotations

from datetime import UTC, datetime, timedelta

import pytest

from src.sensors.btc_regime import SMA_PERIOD, compute_regime
from src.sensors.macro_calendar import filter_relevant, parse_rss_events
from src.sensors.macro_detector import compute_market_skew


# ------------------------------------------------ sensor C: régimen de BTC ---

def test_sin_historia_suficiente_no_inventa_regimen():
    """
    Con menos de SMA_PERIOD+1 cierres devuelve None, no un número inventado.

    Es la misma disciplina que `trend/core.moving_average`: ante datos
    insuficientes se avisa, no se rellena.
    """
    assert compute_regime([100.0] * SMA_PERIOD) is None
    assert compute_regime([]) is None


def test_precio_sobre_la_media_es_bull():
    closes = [100.0] * SMA_PERIOD + [150.0]
    r = compute_regime(closes)
    assert r["regime"] == "bull"
    assert r["current_price"] == 150.0


def test_precio_bajo_la_media_es_bear():
    closes = [100.0] * SMA_PERIOD + [50.0]
    assert compute_regime(closes)["regime"] == "bear"


def test_la_media_ignora_la_historia_vieja():
    """
    La SMA usa los últimos SMA_PERIOD cierres, NO todos los que le pasen.

    Si tomara la lista entera, agregar historia vieja movería la señal — y el
    régimen dependería de cuántos datos hubiera en la base, no del mercado.
    """
    ruido_viejo = [1.0] * 500
    closes = ruido_viejo + [100.0] * SMA_PERIOD + [110.0]
    sin_ruido = [100.0] * SMA_PERIOD + [110.0]

    assert compute_regime(closes)["sma"] == pytest.approx(
        compute_regime(sin_ruido)["sma"]
    ), "500 cierres viejos no deben mover la media"


def test_la_media_INCLUYE_el_precio_actual():
    """
    Convención del proyecto, fijada acá porque no estaba escrita en ningún lado:
    la ventana es `closes[-200:]`, así que la media de hoy **incluye el cierre de
    hoy** y deja afuera el más viejo.

    Es lo estándar en análisis técnico (TradingView calcula igual) y coincide con
    `src/trend/core.moving_average`, que es el que opera el bot. Que ambos usen
    la misma convención NO es casualidad ni es negociable: si alguien "corrige"
    uno de los dos para excluir el precio actual, el sensor y el bot pasarían a
    hablar de cosas distintas.
    """
    closes = [100.0] * SMA_PERIOD + [110.0]
    # ventana = 199 valores de 100 + el 110 de hoy
    esperado = (100.0 * (SMA_PERIOD - 1) + 110.0) / SMA_PERIOD
    assert compute_regime(closes)["sma"] == pytest.approx(esperado)

    from src.trend.core import moving_average
    assert moving_average(closes, SMA_PERIOD) == pytest.approx(esperado), (
        "el sensor y el core del bot deben calcular la MA igual"
    )


def test_la_distancia_a_la_media_es_porcentual_y_con_signo():
    """Positiva cuando el precio está arriba, negativa cuando está abajo."""
    r = compute_regime([100.0] * SMA_PERIOD + [110.0])
    assert r["distance_pct"] > 0
    assert r["distance_pct"] == pytest.approx(
        (r["current_price"] - r["sma"]) / r["sma"] * 100
    )

    r = compute_regime([100.0] * SMA_PERIOD + [90.0])
    assert r["distance_pct"] < 0


# ------------------------------------------- sensor A: sesgo del mercado -----

def test_con_menos_de_tres_pares_no_hay_conclusion():
    """Tres pares es el mínimo para hablar de "el mercado"; con menos, silencio."""
    assert compute_market_skew([{"global_percentile": 10}] * 2) is None
    assert compute_market_skew([]) is None


def test_los_pares_sin_percentil_se_ignoran_sin_romper():
    """Un par sin dato no puede tumbar el sensor ni ensuciar el promedio."""
    rankings = [
        {"global_percentile": 10},
        {"global_percentile": None},
        {"global_percentile": 20},
        {"global_percentile": 30},
    ]
    r = compute_market_skew(rankings)
    assert r["n_pairs"] == 3
    assert r["avg_percentile"] == pytest.approx(20.0)


def test_cuenta_los_extremos_de_cada_lado():
    """
    Los extremos son la señal de "lluvia macro": todos amontonados de un lado.

    Es exactamente lo que pasó el 13/05/2026 con el PPI, cuando el promedio se
    fue a 19,7 y el sensor disparó apenas se lo desplegó.
    """
    rankings = [{"global_percentile": p} for p in (5, 10, 50, 90, 95)]
    r = compute_market_skew(rankings)
    assert r["n_extreme_low"] == 2      # 5 y 10 están por debajo de 15
    assert r["n_extreme_high"] == 2     # 90 y 95 por encima de 85
    assert r["n_pairs"] == 5


def test_percentiles_en_texto_no_rompen_el_promedio():
    """La DB puede devolver Decimal o str: el sensor los convierte, no explota."""
    rankings = [{"global_percentile": v} for v in ("10", "20", "30")]
    assert compute_market_skew(rankings)["avg_percentile"] == pytest.approx(20.0)


# --------------------------------------- sensor B: calendario macro ----------

def _xml(titulo, pais, fecha, hora, impacto):
    return f"""<weeklyevents><event>
        <title>{titulo}</title><country>{pais}</country>
        <date>{fecha}</date><time>{hora}</time><impact>{impacto}</impact>
    </event></weeklyevents>"""


def test_parsea_un_evento_bien_formado():
    eventos = parse_rss_events(_xml("USD CPI m/m", "USD", "May 13, 2026",
                                    "8:30am", "High"))
    assert len(eventos) == 1
    assert eventos[0]["title"] == "USD CPI m/m"
    assert eventos[0]["country"] == "USD"
    assert eventos[0]["impact"] == "high"


def test_xml_basura_no_explota():
    """
    ForexFactory puede devolver HTML de error o vacío. El sensor devuelve una
    lista vacía, no una excepción que tumbe el ciclo de señales.
    """
    assert parse_rss_events("") == []
    assert parse_rss_events("<html>502 Bad Gateway</html>") == []
    assert parse_rss_events("<event><title></title></event>") == []


def test_evento_sin_fecha_se_descarta():
    assert parse_rss_events(_xml("USD CPI", "USD", "", "8:30am", "High")) == []


def test_solo_pasa_lo_que_es_US_alto_impacto_y_proximo():
    """
    El filtro tiene cuatro condiciones y las cuatro tienen que cumplirse.

    Sin esto el bot avisaría de cada dato de Nueva Zelanda a las 3 de la mañana,
    y un aviso que llega siempre entrena a ignorarlo.
    """
    pronto = datetime.now(UTC) + timedelta(hours=6)
    lejos = datetime.now(UTC) + timedelta(days=5)
    pasado = datetime.now(UTC) - timedelta(hours=2)

    base = {"country": "USD", "impact": "high", "title": "USD CPI m/m"}
    eventos = [
        {**base, "datetime_utc": pronto},                                  # pasa
        {**base, "datetime_utc": lejos},                                   # muy lejos
        {**base, "datetime_utc": pasado},                                  # ya ocurrió
        {**base, "country": "EUR", "datetime_utc": pronto},                # no es US
        {**base, "impact": "low", "datetime_utc": pronto},                 # bajo impacto
        {**base, "title": "Bank Holiday", "datetime_utc": pronto},         # irrelevante
    ]
    r = filter_relevant(eventos)
    assert len(r) == 1
    assert r[0]["datetime_utc"] == pronto


def test_sin_eventos_relevantes_devuelve_vacio():
    assert filter_relevant([]) == []
