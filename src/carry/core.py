"""
Carry delta-neutral — lógica pura (sin I/O).

La estrategia (validada en EXP-03, ver reports/experimentos/03_carry_delta_neutral.md):
comprar spot + shortear el perp del mismo par = delta cero; mientras el funding
sea positivo, el lado short del perp lo cobra cada 8h. NO se predice el precio:
se cobra el peaje que pagan los apalancados long.

Este módulo NO toca DB, red ni logs (Mandamiento 4). Recibe datos en memoria y
decide: qué par tiene el mejor carry, si conviene rotar, y cuánto funding se
cobró. El adapter (live.py) le trae los datos y ejecuta lo que core decide.

Decisiones de diseño heredadas del prototipo de backtest (carry_prototype.py),
mantenidas IDÉNTICAS para que paper == backtest:
- Ranking por funding ACUMULADO de los últimos LOOKBACK_DAYS (no spot puntual:
  un pico de funding de un settlement es ruido; la suma de 30d es la señal).
- Rotar SOLO si la mejora proyectada supera el costo de rotación (evita el
  baile de cambiar de par por diferencias que los fees se comen).
- Salir a cash si el carry del par tenido se da vuelta (funding 30d < 0).
"""

from __future__ import annotations

from dataclasses import dataclass

# Parámetros de la estrategia. Mismos valores que el prototipo de backtest
# (tools/analysis/carry_prototype.py) — si cambian acá, cambian allá, y se
# re-valida. Son la fuente única (Mandamiento 1) para el bot vivo.
LOOKBACK_DAYS = 30
# Costo de una rotación completa (cerrar 2 patas + abrir 2 patas):
#   2 patas perp  × (taker 0.05% + slippage 0.02%) = 0.14%
#   2 patas spot  × (taker spot 0.10% + slippage 0.02%) = 0.24%
# = 0.38% del notional. Entrada o salida sola = media rotación.
ROTATION_COST_PCT = 0.38
HALF_ROTATION_PCT = ROTATION_COST_PCT / 2


@dataclass(frozen=True)
class CarryDecision:
    """Qué hacer este ciclo. action ∈ {hold, enter, rotate, exit, stay_out}."""
    action: str
    target_symbol: str | None          # par al que ir (None si exit/stay_out)
    reason: str                        # explicación legible para logs/Telegram


def best_carry_symbol(cum_funding_30d: dict[str, float]) -> tuple[str | None, float]:
    """
    Devuelve (símbolo, funding_acumulado_30d) del par con mejor carry positivo.
    Si ningún par tiene carry 30d positivo, devuelve (None, 0.0).

    cum_funding_30d: {symbol: suma de funding rates settled de los últimos 30d}.
    Un valor positivo significa que el short del perp cobró en neto en la ventana.
    """
    if not cum_funding_30d:
        return None, 0.0
    sym, val = max(cum_funding_30d.items(), key=lambda kv: kv[1])
    if val <= 0:
        return None, 0.0
    return sym, val


def decide(
    held_symbol: str | None,
    cum_funding_30d: dict[str, float],
) -> CarryDecision:
    """
    Decisión pura del ciclo. Replica la lógica del prototipo de backtest.

    - Sin posición: entrar al mejor par si su carry 30d > 0 (paga la media
      rotación de entrada con el funding futuro esperado).
    - Con posición: si el carry del par tenido se dio vuelta (< 0), salir.
      Si hay otro par cuyo carry 30d supera al actual por más que el costo de
      rotación completa, rotar. Si no, mantener.
    """
    leader, leader_val = best_carry_symbol(cum_funding_30d)

    if held_symbol is None:
        if leader is None:
            return CarryDecision("stay_out", None,
                                 "ningún par con carry 30d positivo")
        return CarryDecision("enter", leader,
                             f"mejor carry: {leader} (funding 30d {leader_val:+.4%})")

    held_val = cum_funding_30d.get(held_symbol, None)
    # Par tenido sin dato (deslistado / sin funding reciente): salir por prudencia.
    if held_val is None:
        return CarryDecision("exit", None,
                             f"{held_symbol} sin funding 30d disponible")
    if held_val < 0:
        return CarryDecision("exit", None,
                             f"{held_symbol} dio vuelta el carry (30d {held_val:+.4%})")

    if leader and leader != held_symbol:
        edge_gain = leader_val - held_val
        if edge_gain > ROTATION_COST_PCT / 100.0:
            return CarryDecision(
                "rotate", leader,
                f"rotar {held_symbol} ({held_val:+.4%}) → {leader} "
                f"({leader_val:+.4%}), mejora {edge_gain:+.4%} > costo rotación",
            )

    return CarryDecision("hold", held_symbol,
                         f"mantener {held_symbol} (carry 30d {held_val:+.4%})")


def funding_pnl(notional_usd: float, funding_rate: float) -> float:
    """
    PnL del settlement: el short del perp cobra (notional × funding) cuando el
    funding es positivo, y lo paga cuando es negativo. La pata spot no cobra
    funding (es spot). Delta-neutral: el PnL direccional es ~0 por construcción.
    """
    return notional_usd * funding_rate


def rotation_cost(notional_usd: float, full: bool) -> float:
    """Costo en USD de una rotación (full=True) o media rotación (entrada/salida)."""
    pct = ROTATION_COST_PCT if full else HALF_ROTATION_PCT
    return notional_usd * pct / 100.0
