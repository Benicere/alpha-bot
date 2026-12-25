"""
Costos de operar — fuente única (Mandamiento 1).

Vivían dentro de `src/backtest/engine.py`, que importa pandas y numpy. Cualquier
módulo que solo quería saber cuánto cobra Binance se llevaba **38 MB de pandas
de arriba** — en un VPS de 961 MB sin swap, eso es la diferencia entre correr y
que el kernel te mate el proceso (el bot venía siendo matado ~1 vez cada 2 días).

Este archivo NO importa nada. Ese es todo el punto: se puede importar desde
cualquier lado sin arrastrar el mundo.

`engine.py` los re-exporta para no romper a los que ya importaban de ahí.
"""

MAKER_FEE = 0.0002   # 0.02% (no se usa hoy: el live abre con market orders, siempre taker)
TAKER_FEE = 0.0005   # 0.05%  (corregido 28/05/2026: antes estaba 0.04% por error)
SLIPPAGE = 0.0002    # 0.02% por lado (asunción de modelo, no es fee de Binance)
ROUND_TRIP_FEE = 2 * (TAKER_FEE + SLIPPAGE)  # 0.14% (entry taker + exit taker)

# Fee del mercado SPOT de Binance (VIP 0). Más caro que futuros: 0.10% vs 0.05%.
SPOT_TAKER_FEE = 0.0010

# ETFs de Wall Street (trader DeepSeek, 02/11/2026). Los brokers minoristas no
# cobran comisión, pero el spread y la subasta de apertura sí cuestan. 0,05% por
# lado es una cota conservadora para SPY/QQQ (spread ~0,01%) y razonable para
# GLD/TLT/USO. Es un supuesto de modelo, como SLIPPAGE: no hay broker detrás.
ETF_COSTO = 0.0005
