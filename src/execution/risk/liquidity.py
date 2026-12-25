"""
Filtro de liquidez: solo operamos pares con volumen 24h suficiente.

Por que este filtro:
Pares con poco volumen tienen spreads grandes y slippage real mas alto que el
asumido. Operarlos con un stake de $500-1000 puede mover el precio en contra
nuestra antes de poder ejecutar.

El threshold vive en config/infra.yaml > data.min_daily_volume_usd
(Mandamiento 1: una sola fuente de verdad).
"""


async def check_liquidity(symbol: str, executor) -> tuple[bool, str]:
    """Devuelve (allowed, reason). True si el simbolo cumple el threshold."""
    min_volume_usd = executor.cfg["data"]["min_daily_volume_usd"]

    ticker = await executor.get_ticker_info(symbol)
    if ticker is None:
        return False, f"Cannot fetch ticker for {symbol}"
    volume_24h = ticker.get("quoteVolume") or 0
    if volume_24h < min_volume_usd:
        return False, (
            f"{symbol} volume ${volume_24h / 1e6:.1f}M < "
            f"${min_volume_usd / 1e6:.0f}M minimum"
        )
    return True, "OK"
