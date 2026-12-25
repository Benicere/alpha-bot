"""
Trend following con vol targeting — lógica pura (sin I/O).

La estrategia (validada en patio_de_recreo/HALLAZGO.md): si el precio de un
activo está por encima de su media móvil de MA_WINDOW días, estar comprado; si
está por debajo, en efectivo. La exposición total se escala para apuntar a una
volatilidad objetivo: cuando el mercado se pone violento, se achica; cuando se
calma, vuelve al 100%. NUNCA apalanca (cap 1.0).

NO predice nada. No tiene take profit ni stop loss: la salida es que la
tendencia se dé vuelta. Su valor no es ganar más que comprar y esperar (gana
parecido) sino perder mucho menos (-25% contra -76% en el backtest de 6 años).

Este módulo NO toca DB, red ni logs (Mandamiento 4). Recibe precios en memoria
y devuelve pesos objetivo. El adapter (live.py) trae los datos y ejecuta.

PARIDAD CON EL BACKTEST (lo que hace confiable a este archivo):
`tools/analysis/trend_replay.py` corre ESTE core contra 6 años de historia y
compara peso por peso contra el backtest de `patio_de_recreo/`. Si alguien toca
los parámetros de acá sin re-correr el replay, el bot vivo deja de ser la
estrategia validada — que es exactamente el error que costó 54 días con el carry.
"""

from __future__ import annotations

import math
from dataclasses import dataclass, field

# --- Parámetros de la estrategia (fuente única, Mandamiento 1) --------------
# Elegidos en patio_de_recreo: MA de 200 días es el estándar de la industria
# desde hace 40 años (no se optimizó a posteriori); el vol target de 30% está
# en el medio de una meseta amplia (24 de 50 combinaciones probadas dan
# CAGR>20% con caída <=35%), así que el resultado no depende de acertarlo.
MA_WINDOW = 200
VOL_TARGET = 0.30          # volatilidad anualizada objetivo del portafolio
VOL_WINDOW = 30            # ventana para medir la volatilidad realizada
MAX_LEVERAGE = 1.0         # NUNCA apalancar: sin riesgo de liquidación
TRADING_DAYS = 365         # cripto opera todos los días

# Umbral de rebalanceo: por debajo de esto no se manda orden. El backtest
# rebalancea todos los días sin umbral, lo que en la práctica genera órdenes
# ridículas (la mediana del ajuste diario es 0.03% del capital). Con 1% se
# opera solo cuando vale la pena. El replay verifica que esto NO degrada el
# resultado — si lo degradara, se saca.
MIN_REBALANCE_PCT = 0.01


@dataclass(frozen=True)
class TrendDecision:
    """Qué posición debería tener el bot al cierre de hoy."""
    target_weights: dict[str, float]      # símbolo -> fracción del equity (0..1)
    signals: dict[str, bool]              # símbolo -> ¿está sobre su media?
    vol_scale: float                      # cuánto se achicó por volatilidad
    realized_vol: float                   # volatilidad anualizada medida
    reason: str
    warnings: list[str] = field(default_factory=list)


def moving_average(prices: list[float], window: int = MA_WINDOW) -> float | None:
    """Media móvil simple. None si no hay historia suficiente (no se inventa)."""
    if len(prices) < window:
        return None
    return sum(prices[-window:]) / window


def is_uptrend(prices: list[float], window: int = MA_WINDOW) -> bool | None:
    """¿El último precio está por encima de su media móvil? None si falta historia."""
    ma = moving_average(prices, window)
    if ma is None:
        return None
    return prices[-1] > ma


def daily_returns(prices: list[float]) -> list[float]:
    """Retornos diarios. Ignora precios no positivos (dato roto) sin explotar."""
    out = []
    # strict=False es deliberado: se recorren pares consecutivos, asi que las dos
    # listas tienen largos n y n-1 por construccion. strict=True romperia el bot.
    for prev, cur in zip(prices, prices[1:], strict=False):
        out.append(cur / prev - 1.0 if prev > 0 else 0.0)
    return out


def realized_volatility(returns: list[float], window: int = VOL_WINDOW) -> float | None:
    """Volatilidad anualizada de los últimos `window` retornos. None si falta historia."""
    if len(returns) < window:
        return None
    w = returns[-window:]
    mean = sum(w) / len(w)
    var = sum((r - mean) ** 2 for r in w) / (len(w) - 1)
    return math.sqrt(var) * math.sqrt(TRADING_DAYS)


def vol_scale(realized: float | None, target: float = VOL_TARGET,
              max_leverage: float = MAX_LEVERAGE) -> float:
    """
    Cuánto de la posición nominal tomar, dado el riesgo actual del mercado.

    Si la volatilidad medida es el doble del objetivo, se toma la mitad. El cap
    en `max_leverage` es lo que impide que en mercados calmos el bot se
    apalanque: preferimos rendir de menos antes que poder liquidarnos.
    """
    if realized is None or realized <= 0:
        return 0.0
    return min(target / realized, max_leverage)


def portfolio_returns(price_history: dict[str, list[float]],
                      window: int = MA_WINDOW,
                      max_len: int | None = None) -> list[float]:
    """
    Reconstruye la serie de retornos del portafolio SIN escalar por volatilidad.

    Es lo que necesita el vol targeting para medirse a sí mismo: la volatilidad
    de la estrategia, no la del mercado. Cada día se usan los pesos que la señal
    dictaba con la información de AYER, aplicados al retorno de HOY — el mismo
    cableado temporal que el backtest (nunca se usa el día que se opera).

    `max_len` limita el cálculo a los últimos N retornos. La volatilidad solo
    mira VOL_WINDOW días, así que reconstruir 6 años enteros en cada ciclo es
    trabajo tirado: con max_len el costo por llamada es constante en vez de
    crecer con la historia acumulada.
    """
    symbols = sorted(price_history)
    n = min((len(price_history[s]) for s in symbols), default=0)
    if n < window + 2:
        return []

    desde = window if max_len is None else max(window, n - max_len)
    out = []
    for i in range(desde, n):
        # señal con datos hasta i-1 (cierre de ayer)
        activos = [s for s in symbols
                   if is_uptrend(price_history[s][:i], window)]
        if not activos:
            out.append(0.0)
            continue
        peso = 1.0 / len(activos)
        r = 0.0
        for s in activos:
            prev, cur = price_history[s][i - 1], price_history[s][i]
            r += peso * (cur / prev - 1.0 if prev > 0 else 0.0)
        out.append(r)
    return out


def decide(price_history: dict[str, list[float]],
           window: int = MA_WINDOW,
           target: float = VOL_TARGET) -> TrendDecision:
    """
    Decisión pura del día: qué fracción del equity debería estar en cada activo.

    Los pesos suman `vol_scale` (<= 1.0), nunca más. Lo que no está asignado
    queda en efectivo.
    """
    warnings: list[str] = []
    symbols = sorted(price_history)
    signals: dict[str, bool] = {}

    # INVARIANTE: los historiales tienen que estar alineados por fecha (mismo
    # largo = mismos dias). Si un simbolo pierde un precio y el adapter lo
    # saltea, el ultimo elemento de cada lista deja de ser el mismo dia y la
    # senal se calcula contra fechas distintas — un error silencioso que el
    # backtest jamas mostraria. Se avisa fuerte en vez de operar a ciegas.
    largos = {s: len(price_history[s]) for s in symbols}
    if len(set(largos.values())) > 1:
        warnings.append(f"HISTORIALES DESALINEADOS {largos}: el adapter debe "
                        "entregar la misma cantidad de dias por simbolo")

    for s in symbols:
        up = is_uptrend(price_history[s], window)
        if up is None:
            warnings.append(f"{s}: historia insuficiente "
                            f"({len(price_history[s])}/{window} días)")
            signals[s] = False
        else:
            signals[s] = up

    activos = [s for s, up in signals.items() if up]
    # +5 de colchón sobre la ventana de volatilidad: cuesta nada y evita quedarse
    # corto si algún símbolo tiene un día menos de historia que el resto.
    port_rets = portfolio_returns(price_history, window, max_len=VOL_WINDOW + 5)
    rvol = realized_volatility(port_rets)
    if rvol is None and activos:
        warnings.append("sin volatilidad medible todavía: se queda afuera")
    scale = vol_scale(rvol, target)

    if not activos:
        return TrendDecision({s: 0.0 for s in symbols}, signals, scale,
                             rvol or 0.0,
                             "ningún activo sobre su media: todo en efectivo",
                             warnings)

    peso = scale / len(activos)
    weights = {s: (peso if signals[s] else 0.0) for s in symbols}
    vol_txt = f"{rvol:.0%}" if rvol is not None else "sin medir"
    return TrendDecision(
        weights, signals, scale, rvol or 0.0,
        f"comprado en {', '.join(activos)} | exposición {scale:.0%} "
        f"(vol medida {vol_txt} vs objetivo {target:.0%})",
        warnings,
    )


def rebalance_orders(current_weights: dict[str, float],
                     target_weights: dict[str, float],
                     equity_usd: float,
                     min_pct: float = MIN_REBALANCE_PCT) -> dict[str, float]:
    """
    Qué órdenes mandar, en USD (positivo = comprar, negativo = vender).

    Solo devuelve las que superan `min_pct` del equity: sin este filtro el bot
    mandaría órdenes de centavos todos los días, porque el ajuste por
    volatilidad mueve el peso objetivo constantemente.
    """
    orders: dict[str, float] = {}
    for s in set(current_weights) | set(target_weights):
        delta = target_weights.get(s, 0.0) - current_weights.get(s, 0.0)
        if abs(delta) >= min_pct:
            orders[s] = delta * equity_usd
    return orders
