# ALT-02 — Arbitraje de funding entre exchanges (pre-registrado 12/06/2026)

> Firmado ANTES de descargar datos de Bybit y de correr cualquier backtest.

## Hipótesis

El funding de un mismo par NO es igual en todos los exchanges: cada uno tiene su
propia multitud apalancada. Si BTC paga +15%/año de funding en Binance y +5% en
Bybit, se puede shortear el perp donde el funding es alto y longuear el perp
donde es bajo: delta cero (las dos patas son el mismo activo) y se cobra el
DIFERENCIAL. A diferencia del carry simple (ALT-01), acá las DOS patas generan
flujo y no hace falta pata spot. La pregunta es si el diferencial histórico,
neto de costos, paga más que el carry simple — porque exige infraestructura
multi-exchange (capital partido en dos mostradores, rebalanceos entre ellos).

## Criterio de muerte (FIRMADO ANTES DE CORRER — no se renegocia)

1. **APY neto mediano (2022-2026) ≥ 12% simulado** (comparable al 16.5% simulado
   del carry: la complejidad extra de operar DOS exchanges tiene que pagarse;
   si rinde menos o igual que el carry simple, no tiene razón de existir) →
   si no llega, **MUERTO**.
2. **Ningún año calendario negativo** → si aparece uno, **MUERTO**.
3. **Rotación con costos honestos**: 4 patas perp (0.05% taker + 0.02% slippage
   c/u) por rotación de par, y el diferencial se cobra solo cuando AMBOS lados
   liquidaron. Si solo es positivo con rotación gratis → **MUERTO**.
4. **Frecuencia de oportunidad**: el diferencial aprovechable (neto de costos)
   tiene que existir ≥ 30% del tiempo en al menos 3 pares. Un arbitraje que
   aparece 2 semanas por año no sostiene una operación → **MUERTO**.

## Método

- Datos: funding settled de Binance (ya en DB, verificado) + funding histórico
  de Bybit vía API pública (ccxt `fetch_funding_rate_history`), para los pares
  líquidos comunes (BTC, ETH, SOL, XRP, DOGE, BNB, ADA, LTC y los que haya).
- Estrategia ingenua pre-fijada: por cada par, en cada settlement, si el
  diferencial de funding acumulado 30d entre exchanges supera el costo de
  rotación proyectado, estar posicionado short en el exchange caro / long en el
  barato. Salir cuando el diferencial 30d se invierte o cae bajo el costo.
- Reportar por año: diferencial bruto cobrado, rotaciones, costos, APY neto,
  % del tiempo con posición activa.
- Script en `Alternativas/02_funding_arb_exchanges/` reutilizando el patrón de
  `tools/analysis/carry_prototype.py`.

## Resultados (corrido 12/06/2026)

Datos: 4.870 settlements por par (2022-2026), 10 pares, Bybit oficial vía ccxt.

| Año | APY neto portfolio |
|---|---|
| 2022 | -0.77% |
| 2023 | +0.05% |
| 2024 | -0.15% |
| 2025 | +0.05% |
| 2026 (parcial) | -0.55% |

Por par: TODOS entre -0.9% y +0.8% APY. El mejor (BNB, +0.75%) está activo el
57% del tiempo y aun así no paga ni la décima parte del criterio.

## Veredicto (cerrado 12/06/2026)

**MUERTO.** APY mediano -0.15% vs criterio ≥12%. El diferencial de funding
entre Binance y Bybit existe, pero es tan chico que las 4 patas de costos se
lo comen entero: estos dos mostradores ya están arbitrados milimétricamente
entre sí por jugadores con costos menores que los nuestros. Ni un año del
período cumple. No hay zona gris: la mecánica está muerta para un jugador
retail con fees taker.
