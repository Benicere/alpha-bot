# ALT-05 — Momentum / trend following en cripto (pre-registrado 06/08/2026)

> **Firmado ANTES de correr un solo backtest.** Los criterios de muerte no se
> renegocian después de ver los números. Si el resultado queda "justo por
> debajo", está muerto igual.

## Por qué esta mecánica y no otra

Las 7 variantes que este proyecto mató eran **anomalías**: ineficiencias que
existieron, fueron arbitradas y se extinguieron (la señal de funding+OI pasó de
600 a 50 trades en dos años). El momentum es otra cosa: es una de las poquísimas
mecánicas con **fuente de rendimiento identificable y evidencia de décadas** en
futuros tradicionales (time-series momentum, Moskowitz-Ooi-Pedersen 2012). La
fuente es prima de riesgo, no ineficiencia: quien sigue tendencias absorbe el
riesgo que los hedgers quieren sacarse de encima, y cobra por hacerlo. Las primas
de riesgo persisten porque **siempre tiene que haber alguien del otro lado**; las
anomalías no.

Eso importa para este proyecto en particular: si el autor va a validar hoy algo
que operaría dentro de años (cuando ahorre el capital), tiene que ser algo con
chance de seguir vivo para entonces. Una anomalía no califica.

**Lo que NO se está afirmando:** que el momentum funcione en cripto. En futuros
tradicionales está documentado; en cripto la evidencia es mucho más corta y el
período disponible (2020-2026) incluye un bull histórico que puede inflar
cualquier estrategia direccional long. Por eso el criterio 2 (estabilidad entre
períodos) es el que más peso tiene acá.

## Dos estrategias a probar

**A — Time-series momentum (trend following clásico).** Para cada par, mirar el
retorno de los últimos N períodos. Si es positivo, estar LONG; si es negativo,
estar SHORT (o afuera, según variante). Cada par se juzga contra sí mismo. Es la
estrategia de los CTA.

**B — Cross-sectional momentum.** Rankear todos los pares por retorno pasado,
comprar los k mejores y shortear los k peores. Es relativa, no absoluta:
funciona aunque todo el mercado caiga, porque apuesta a la dispersión entre
pares, no a la dirección del conjunto.

Son mecánicamente distintas y responden a preguntas distintas. Se prueban las
dos porque comparten el 90% del código y de los datos.

## Criterio de muerte (FIRMADO — no se renegocia)

La vara: el proyecto ya tiene un activo de ~8% anual **sin riesgo direccional**
(el carry) y un earn de USDT paga 5-8% sin hacer nada. Una estrategia
direccional, que va a tener drawdowns grandes y años malos, tiene que pagar
**bastante más** para justificar existir. Si no, es tomar riesgo gratis.

1. **Screening (2020-2026, 36 pares, fees reales 0.14% RT + slippage):** tiene
   que existir una **familia** de configs (≥ 3 vecinas en el grid, vecindad
   plana — no un pico aislado) con **CAGR neto ≥ 15% Y Sharpe ≥ 0.8 Y MaxDD ≤ 35%**.
   Si el mejor resultado es un pico aislado rodeado de configs malas, es ruido
   → **MUERTO**.
2. **Estabilidad temporal (el que más pesa):** split A (2020-2022) vs B
   (2023-2026). Ambos períodos con CAGR neto > 0, y el reciente ≥ 60% del viejo.
   Si la zona ganadora del grid salta de lugar entre períodos → **MUERTO**.
   *(Este es el criterio que mató a EXP-01, al SHORT y a media tesis. Es el que
   detecta "funcionaba antes, ya no".)*
3. **Walk-forward sin look-ahead:** ventanas de 180 días train / 90 test, paso
   90. Parámetros elegidos SOLO con datos hasta `train_end`. **≥ 60% de ventanas
   out-of-sample con retorno positivo** → si no, **MUERTO**.
4. **Sensibilidad a costos:** con costos al doble, conservar ≥ 50% del CAGR; con
   costos al triple, seguir con CAGR > 0 → si no, **MUERTO** (el edge dependería
   de fees finos que un retail no tiene).
5. **Stress por bootstrap de bloques:** P90 del MaxDD ≤ 40%, y probabilidad de
   perder ≥ 50% del capital < 5% → si no, **MUERTO**.
6. **Capacidad (el barrido de capitales):** con modelo de impacto de mercado, el
   CAGR a $100.000 no puede caer más de 20% relativo al de $10.000. Si cae más,
   no es muerte pero **queda anotado el techo de capital** — el número honesto
   pasa a ser el del capital al que la estrategia todavía respira.

**Para pasar, hay que cumplir 1-5 completos.** Cumplir 4 de 5 es MUERTO, no
"prometedor".

## Método

- **Datos**: velas 1h de la DB local (1.726.894 filas, 37 pares, 2020-02 →
  2026-06), universo `config/pairs.yaml > approved` (36 pares por mérito). Los
  mismos datos verificados que usaron los experimentos anteriores.
- **Fees**: `TAKER_FEE` 0.05% + `SLIPPAGE` 0.02% por lado, del motor real
  (`src/backtest/engine.py`) — 0.14% round trip. Se cobra en **cada rebalanceo**
  sobre el notional que efectivamente rota, no sobre el total.
- **Motor**: portafolio propio (`backtest_momentum.py`), NO `_simulate_trades`.
  Razón honesta: el motor del proyecto es de trades discretos con SL/TP fijos, y
  el trend following no tiene take profit — su salida es la reversión de la
  señal. Forzarlo al motor viejo mediría otra estrategia. Se reutilizan las
  constantes de fees, la carga de datos y el patrón de walk-forward.
- **Sin look-ahead**: toda señal en la barra `t` usa solo datos hasta `t`, y la
  ejecución ocurre en `t+1` al precio de cierre siguiente.
- **Sizing**: capital repartido entre las posiciones activas, con dos variantes
  pre-fijadas (equal weight / inverso a la volatilidad). Sin apalancamiento.

### Grid PRE-REGISTRADO (no se expande después de ver resultados)

**Estrategia A (time-series momentum):**
- Lookback: **24, 72, 168, 336, 720 horas** (1d, 3d, 7d, 14d, 30d)
- Rebalanceo: **24, 168 horas**
- Dirección: **long-only** / **long-short**
- Sizing: **equal weight** / **inverso a volatilidad**
- → 5 × 2 × 2 × 2 = **40 configs**

**Estrategia B (cross-sectional momentum):**
- Lookback: **24, 72, 168, 336, 720 horas**
- k (cuántos arriba y abajo): **3, 5, 8**
- Rebalanceo: **24, 168 horas**
- Dirección: **long-only (top-k)** / **long-short (top-k vs bottom-k)**
- → 5 × 3 × 2 × 2 = **60 configs**

**Total: 100 configs.** Cada una se corre en período completo + los 2 splits.

### Barrido de capitales (criterio 6)

Capitales: **$1.000, $10.000, $100.000, $1.000.000**. Modelo de impacto de
mercado pre-fijado: costo adicional por orden = `k * (orden / volumen_horario)`
aplicado sobre el notional, con k = 0.1 (una orden que equivale al volumen de
una hora entera mueve el precio 10%). Es un modelo grueso y **conservador a
propósito**: el objetivo es encontrar el techo, no estimarlo con precisión.

## Resultados (corrido 06/08/2026)

Datos: 2.294 días × 36 pares (2020-03-01 → 2026-06-11). 100 configs × 3 períodos.
CSVs: `momentum_results.csv`, `momentum_splitA_2020_2022.csv`,
`momentum_splitB_2023_2026.csv`, `stress_*.csv`.

### Validación del motor antes de creerle nada

18 tests de sanidad (`check_motor_momentum.py`): buy&hold replica el activo,
costos coinciden con el turnover acumulado, drift de pesos entre rebalanceos,
métricas, y **el test de look-ahead**: una señal que usa el retorno del mismo
día da 46% de aciertos (azar), que es lo que debe pasar si los pesos se aplican
a la barra siguiente. Se encontró y arregló un off-by-one: con `i % rebalance_d`
las configs semanales arrancaban invertidas el día 7 y las diarias el día 1, así
que no eran comparables entre sí.

### Benchmark: la vara de no hacer nada (mismo universo, mismos costos)

| | CAGR | Sharpe | MaxDD |
|---|---|---|---|
| BTC hold | 36,0% | 0,81 | -76,7% |
| ETH hold | 36,3% | 0,79 | -79,4% |
| Equal-weight 36 (hold) | 34,2% | 0,78 | -77,4% |

### Criterio por criterio

**1. Screening — FALLA.** **0 de 100 configs** cumplen las tres condiciones
juntas. Por separado: 70 configs con CAGR ≥ 15%, 54 con Sharpe ≥ 0.8, y
**0 con MaxDD ≤ 35%**. La distribución de drawdown: mejor -36,1%, mediana
-80,6%, peor -99,7%. La estrategia gana mucho y se hunde igual de fuerte.

**2. Estabilidad temporal — PASA.** 66/100 configs con CAGR > 0 en ambos
períodos; 22 con el período reciente ≥ 60% del viejo; 3 de las top-5 coinciden
entre splits → **sin salto de zona**. *Es el primer experimento del proyecto que
pasa este criterio*, el mismo que mató a EXP-01, al SHORT y a media tesis.

**3. Walk-forward — PASA (justo).** 23 ventanas OOS, **15 positivas = 65%**
(criterio ≥ 60%). Retorno OOS mediano +13,5%, peor ventana -38,4%, MaxDD OOS
mediano -16,1%.

**4. Costos — PASA.** Con costos al doble las tres configs conservan 68-88% del
CAGR; al triple siguen positivas (39-78%). El edge no depende de fees finos.

**5. Bootstrap por bloques (5.000 años sintéticos) — FALLA para las configs de
alto retorno.**

| Config | MaxDD P90 | P(perder 50% del capital) | Veredicto |
|---|---|---|---|
| mejor CAGR (cross-sec long-only k=3) | -75,7% | **68,3%** | FALLA |
| mejor Sharpe (cross-sec long-only k=5) | -72,0% | **55,2%** | FALLA |
| mejor MaxDD (cross-sec **long-short** k=5) | -35,8% | 0,6% | PASA |

Dos de cada tres años sintéticos de la config más rentable terminan con el
capital partido al medio. No es una estrategia: es una ruleta con sesgo favorable.

**6. Capacidad — el hallazgo más importante para la pregunta del autor.**

| Config | $1.000 | $10.000 | $100.000 | $1.000.000 |
|---|---|---|---|---|
| mejor CAGR | 158,1% | 87,2% | 30,4% | **-9,6%** |
| mejor Sharpe | 139,2% | 70,3% | 18,3% | **-18,0%** |
| mejor MaxDD (long-short) | 38,0% | 35,4% | 20,0% | **-10,5%** |

**Esta estrategia va exactamente al revés que el carry: rinde con poco capital y
muere con mucho.** El CAGR a $100k queda en 26-57% del de $10k (el criterio
pedía no caer más de 20%), y a $1M las tres son negativas. La causa es el
rebalanceo frecuente en pares de liquidez media: el impacto de mercado se come
todo. El techo de capital está entre $10.000 y $100.000.

### El asterisco que invalida los números de arriba hacia abajo

**Sesgo de supervivencia, no medible con estos datos.** El universo son los 36
pares que sobrevivieron hasta 2026 *y* pasaron los filtros de calidad de 2026
(3+ años de historia, volumen, no blacklist). En la DB hay **cero pares
delistados**. Una estrategia que compra "lo que más sube" no puede comprar el
token que se fue a cero y salió de Binance, porque no existe en los datos. El
sesgo infla tanto al benchmark como a la estrategia, y **no hay forma de
cuantificarlo sin datos de pares muertos, que el proyecto nunca recolectó**.

Segundo asterisco: el screening base no aplica impacto de mercado (capital
infinito). Los CAGR de tres dígitos son irreales por construcción; los números
del criterio 6 son los honestos.

## Veredicto (cerrado 06/08/2026)

**MUERTO** contra el criterio firmado. Falla el criterio 1 (0 de 100 configs) y
el criterio 5 en toda config con retorno atractivo. La regla firmada dice que
cumplir 4 de 5 es MUERTO, y acá se cumplen 3 de 5.

**Pero es la muerte más informativa de la serie, y conviene registrar por qué:**

1. **Hay señal real de momentum en cripto.** Le gana al buy&hold del mismo
   universo en Sharpe (1,60 vs 0,78) y 54 de 100 configs superan al hold en CAGR.
   No es ruido: pasó estabilidad temporal y walk-forward, cosa que ninguna de las
   7 mecánicas anteriores logró.
2. **Muere por riesgo, no por falta de edge.** Drawdowns de -75% a -90% y 68% de
   probabilidad de partir el capital al medio. Ninguna persona real aguanta eso,
   y el que dice que sí, miente.
3. **La versión long-short es la única civilizada** (MaxDD -36,1%, ruina 0,6%,
   CAGR 38%) y falla el criterio 1 por **1,1 puntos de drawdown**. Está muerta
   igual — el criterio estaba firmado y no se renegocia — pero queda anotado que
   la familia long-short es la dirección con sentido si alguna vez se retoma.
4. **No escala.** A $100.000 el rendimiento cae más de la mitad; a $1M es
   negativo. Para la pregunta que originó el experimento ("¿qué funciona con más
   capital?"), la respuesta de esta mecánica es: **lo contrario de lo que hace
   falta.**

**Lo que NO se hizo, a propósito:** no se agregó al grid un control de exposición
(operar al 50% del capital tendría la mitad del drawdown). Eso habría sido mover
el arco después de ver la pelota. Si alguna vez se prueba, va con pre-registro
propio y sabiendo que la mitad del drawdown también es la mitad del retorno — lo
que dejaría a la familia long-short en ~19% anual con MaxDD ~18%, y ahí el
sesgo de supervivencia pasa a ser la pregunta central, no un asterisco.
