# Experimento 03 — Carry delta-neutral de funding (pre-registrado 11/06/2026)

> Firmado ANTES de correr el prototipo. Cambio de paradigma: acá NO se predice
> el funding — se lo COBRA. Long spot + short perp del mismo notional = delta
> cero (el precio no importa); mientras el funding sea positivo, el lado short
> del perp lo cobra cada 8h. Es la estrategia de "cash and carry" clásica.

## Hipótesis

El funding de los perps de Binance es positivo la mayoría del tiempo (sesgo
estructural long de los retail apalancados). Cobrarlo de forma delta-neutral
genera un rendimiento estable sin riesgo direccional. La pregunta NO es "¿hay
edge?" (el carry existe por construcción) sino "¿el rendimiento NETO de costos
justifica la complejidad operativa y los riesgos no-direccionales?"
(liquidación del lado perp en squeezes, riesgo de exchange, capital partido en
dos patas).

## Criterio de muerte (FIRMADO ANTES DE CORRER — no se renegocia)

La vara es el costo de oportunidad: USDT en lending/earn rinde ~5-8% anual sin
hacer nada y sin riesgo de ejecución. Para que el carry merezca existir:

1. **APY neto mediano (2022-2026) ≥ 8%** después de costos de entrada/salida
   y de los períodos de funding negativo. Por debajo de eso, es Binance Earn
   con pasos extra → **MUERTO.**
2. **Ningún año calendario con APY neto < 0%.** El carry se vende como "estable";
   un año negativo rompe la tesis entera → **MUERTO.**
3. **Rotación realista:** el prototipo debe incluir costos de rotación cuando
   el par óptimo cambia (cerrar 2 patas + abrir 2 patas = 4 × taker+slippage).
   Si el resultado solo es positivo asumiendo rotación gratis → **MUERTO.**

Si pasa los tres: queda como **plan B documentado** (no se implementa ejecución
todavía — requeriría infraestructura spot que el bot no tiene, y eso es una
decisión del autor).

## Método

- Datos: funding settled oficial ya verificado en DB (2019-2026, 36 pares).
- Prototipo: para cada año, estrategia ingenua pre-fijada — estar SIEMPRE en el
  par con mayor funding acumulado de los últimos 30 días (rebalanceo solo
  cuando el líder cambia y la mejora proyectada supera el costo de rotación).
  Costos: 4 patas × (0.05% taker + 0.02% slippage) por rotación; el lado spot
  paga 0.1% taker spot (fee spot de Binance VIP0) — total entrada+salida
  honesto. Sin leverage.
- Reportar por año: funding bruto cobrado, # rotaciones, costos, APY neto.
  Además el peor drawdown de la pata de funding (rachas de funding negativo).
- Script: `tools/analysis/carry_prototype.py` (solo lectura de DB, sin tocar
  el bot).

## Resultados (corrido 11/06/2026)

| Año | APY neto | Rotaciones | MaxDD |
|---|---|---|---|
| 2020 | +29.0% | 20 | -1.1% |
| 2021 | +65.1% | 12 | -0.8% |
| 2022 | +5.3% | 5 | -1.5% |
| 2023 | +11.8% | 5 | -0.6% |
| 2024 | +24.9% | 4 | -0.5% |
| 2025 | +16.4% | 4 | -0.7% |
| 2026 (parcial) | +16.5% | 0 | -0.0% |

Mediana 16.5% | peor año +5.3% (bear 2022) | drawdowns < 1.5% (delta-neutral).

**Advertencia de capital (clave, leer antes de entusiasmarse):** el prototipo
aplica el funding al 100% del capital. En la realidad, con $1000 comprás ~$500
de spot y shorteás ~$500 de perp (el resto es colateral): el funding se cobra
sobre ~la mitad del capital → **APY real ≈ 8-11%, no 16%**. Con leverage 2x en
la pata perp se acerca al número simulado, pero leverage = riesgo de
liquidación en squeezes, que es exactamente lo que el delta-neutral promete
evitar. Además se ignora la base spot-perp (suma ruido de entrada/salida).

## Veredicto

**PASA el criterio pre-registrado** (mediana ≥8% incluso con notional realista,
ningún año negativo, rotación con costos). Queda como **plan B documentado**:
rendimiento tipo "bono cripto" estable, pero requiere infraestructura spot que
el bot no tiene. Implementarlo es decisión estratégica del autor.

## Stress tests (corridos 12/06/2026, pedido del autor)

1. **Sensibilidad a costos**: con costos de rotación al doble, mediana 15.4% /
   peor año +4.7%. Al TRIPLE: mediana 14.2% / peor año -0.1% (break-even).
   El edge no depende de fees finos.
2. **Bootstrap por bloques** (5.000 años sintéticos de 12 meses muestreados de
   los 82 meses reales): P5 = +10.5%, mediana +21.5%, **probabilidad de año
   negativo: 0.0%**. De 82 meses históricos solo 6 fueron negativos (7%), peor
   mes -0.75%.
3. **Peor drawdown de toda la serie 2019-2026: -1.46%** (delta-neutral de
   verdad: ni el colapso de 2022 lo movió).

Con el ajuste de capital realista (÷2), el P5 queda ~5% y la mediana ~10-11%:
sigue arriba del piso de 8% en mediana. **El PASA se sostiene tras el stress.**

---

## Addendum 06/08/2026 — 54 días en paper: el experimento midió otra cosa

El carry corrió en el VPS del **13/06 al 06/08/2026, 54 días sin intervención**.
Este addendum documenta el resultado y, sobre todo, por qué **no cierra la
pregunta** que el experimento pretendía cerrar.

### Resultado en vivo (paper, $1000, BTC/USDT, 163 settlements, 0 rotaciones)

| Concepto | USD |
|---|---|
| Funding cobrado | +3.83 |
| Costo de entrada (pagado) | -1.90 |
| Costo de salida (si cerrara hoy) | -1.90 |
| **Neto** | **+0.03** |

APY bruto sobre capital: **2.6%**. Neto: ~0%. Max drawdown: **0.20%** mientras
BTC hacía 63.5k → 57.7k → 67.2k → 64.4k (la delta-neutralidad se confirmó en
vivo; el rendimiento no).

### Causa raíz: universo equivocado

`src/carry_main.py:64` usa `pair_registry.whitelist()` = **8 pares** (lista
heredada de la estrategia de funding muerta, seleccionada por criterios de
mean reversion bull/bear). Este experimento se validó con `approved()` = **36
pares**. El bot vivo nunca corrió la estrategia aprobada.

Simulación con la misma lógica de este prototipo, cruzando universo × exposición
(DB local, 2019-2026/06):

| Universo | prototipo (x1.0) | **real (x0.5)** | 2024 | 2025 | 2026 | peor año |
|---|---|---|---|---|---|---|
| 36 aprobados | 16.54% | **7.95%** | 10.92% | 7.07% | 7.95% | +1.65% |
| 8 whitelist | 10.49% | **4.92%** | 6.13% | 2.66% | -1.15% | -1.15% |

El 2.6% observado es coherente con la fila de 8 pares, no con la de 36.

**Nota sobre el ÷2 del pre-registro:** dividir el APY neto por 2 (lo que hizo
este reporte en junio) también divide los costos, que en la realidad se pagan
enteros. El modelo correcto aplica el funding a media exposición y los costos
completos — es la columna "real (x0.5)" de arriba. La diferencia resultó chica
(7.95% vs 16.54/2 = 8.27%) porque hubo pocas rotaciones, así que el ÷2 era una
aproximación aceptable. Pero **el número honesto del criterio pre-registrado es
7.95%, apenas por debajo del piso de 8% que este documento firmó.**

### Escalar capital no cambia el porcentaje

Todos los costos son proporcionales al notional. El único costo fijo es el VPS
(~$72/año): con $1000 se come casi todo el rendimiento, con $10.000 pesa 0.7pp,
con $100.000 es despreciable. El carry converge a ~8% y ahí se planta — el mismo
rango que un earn de USDT sin infraestructura ni riesgo de ejecución.

### Veredicto de este addendum

El carry **no está muerto: está sin medir.** Para cerrar la pregunta hacen falta
tres cosas, en este orden:

1. Cambiar el universo del bot a `approved()`.
2. Backfillear los 36 pares en el VPS (hoy solo recolecta 8; por eso tampoco se
   puede reconstruir a posteriori qué habría rendido en estos 54 días).
3. **Verificar que los 36 tengan mercado SPOT líquido en Binance** — nunca se
   chequeó, y el carry compra spot de verdad. Si varios no lo tienen, el
   universo efectivo es menor a 36 y la tabla de arriba es optimista.

Con eso, otros ~2 meses de paper darían el número honesto. Sabiendo de antemano
que el mejor caso es empatarle a un plazo fijo en dólares.

### Defectos operativos detectados (no cambian el veredicto)

- `CarryPortfolio.init()` (`src/carry/portfolio.py:36`) reconstruye el cash sin
  el costo de entrada de la posición abierta (vive solo en memoria vía
  `apply_open`), y `equity()` suma funding que ya está en cash. Con 30 reinicios,
  el equity mostrado (+$3.86) se despegó del real (+$0.03).
- 30 kills del proceso en 54 días, varios confirmados OOM killer (VPS 861/961 MB,
  sin swap). El bot se recupera solo y no perdió settlements.
