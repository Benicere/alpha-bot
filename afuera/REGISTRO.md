# AFUERA — ¿hay algo fuera de cripto que rinda? (pre-registrado 07/09/2026)

> **Firmado ANTES de correr un solo backtest.** Los criterios de muerte no se
> renegocian después de ver los números. Si el resultado queda "justo por
> debajo", está muerto igual. Misma regla que ALT-01 a ALT-05 y el patio.

## De dónde viene esta pregunta

El proyecto probó **9 familias de mecánica y ~100 variantes, todas dentro de
cripto**. Sobrevivió una: trend following con vol targeting sobre BTC+ETH.

La tesis final (`.tex`, `sec:tesis-final`) dejó escrito que el rendimiento
sostenible sale de exactamente cuatro fuentes: **servicio prestado**, **ventaja
estructural**, **prima por riesgo que otros no quieren**, y **trabajo**. Y que
la fuente 2 (ventaja estructural) le está vedada al retail — eso lo mataron
EXP-02 (la señal se evaporó, 600→50 trades) y ALT-02 (APY −0,15%: los
mostradores ya están arbitrados milimétricamente).

Queda entonces una sola pregunta abierta que el proyecto nunca tocó:

> Los tres universos que se probaron —BTC+ETH, 8 grandes, 36 pares— son
> **todos cripto**, con correlación entre sí de ~0,8-0,9. Ampliar dentro de esa
> clase empeoró el resultado (Calmar 1,22 → 0,63 → 0,38). Pero eso no refuta la
> diversificación: la confirma. Diversificar exige correlación cerca de CERO,
> y en cripto eso no existe.
>
> **¿La misma mecánica que ya funciona, aplicada a activos que de verdad no se
> mueven juntos, rinde mejor que la que corre hoy?**

Es fuente 3 (prima por riesgo), la misma de la que ya vive el bot. No se apuesta
a encontrar una ineficiencia nueva: se apuesta a que la diversificación es el
único almuerzo gratis que queda, que es lo que hacen los CTA hace 40 años.

## Por qué esto importa más que "otro CAGR"

El cuello de botella del bot actual **no es el retorno: es el Sharpe de 1,18**,
que obliga a esperar ~4,7 años para distinguir señal de suerte. La
diversificación es la única palanca conocida que sube el Sharpe sin cambiar la
estrategia — y un Sharpe más alto **acorta el tiempo necesario para validarla**.

## Universo

Seis clases de activo que históricamente NO se mueven juntas, todas vía ETF
(sin futuros, sin apalancamiento, accesibles con capital chico):

| Ticker | Qué es | Desde |
|---|---|---|
| SPY | Acciones EE.UU. (S&P 500) | 1993 |
| EFA | Acciones internacionales desarrolladas | 2001 |
| IEF | Bonos del Tesoro US 7-10 años | 2002 |
| TLT | Bonos del Tesoro US 20+ años | 2002 |
| GLD | Oro físico | 2004 |
| DBC | Canasta de commodities | 2006 |

**Período**: 2006-02 → hoy (~20 años). Arranca cuando existen los seis. Incluye
2008 (crisis financiera), 2020 (covid), 2022 (inflación + el año en que
acciones y bonos cayeron juntos). Es una muestra dura a propósito.

**Sobre sesgo de supervivencia**: es el asterisco que invalidó parcialmente a
ALT-05 (36 criptos, cero delistados en la muestra). Acá es **estructuralmente
menor**: son índices amplios que se rebalancean solos y deuda del Tesoro de
EE.UU. El S&P 500 expulsa a sus muertos y sigue; ningún token hace eso. No es
cero sesgo, pero no es comparable.

## Mecánicas a probar

- **M1 — Trend absoluto multi-activo.** Cada activo contra su media móvil:
  arriba → comprado, abajo → efectivo. Reparto igual entre los que estén
  arriba, exposición escalada por volatilidad. *Es literalmente el core que
  corre hoy, con otro universo.*
- **M2 — Momentum transversal (dual momentum).** Rankear los seis por retorno
  pasado y tener los top-k, con filtro absoluto (solo si el retorno es > 0).
- **M3 — Paridad de riesgo.** Pesos inversamente proporcionales a la
  volatilidad de cada activo, sin señal direccional. Diversificación pura.
- **Varas de comparación** (no son estrategias, son el listón): SPY solo,
  60/40 SPY-TLT rebalanceado, y reparto igual entre los seis.

## Criterio de muerte (FIRMADO — no se renegocia)

1. **Screening.** Al menos una configuración con **Sharpe ≥ 0,8** Y **MaxDD ≤
   25%** Y **CAGR ≥ 8%**, las tres juntas. Sharpe 0,8 es la vara de un CTA
   real; MaxDD 25% es lo que el trend de cripto ya tolera; **por debajo de 8%
   anual no hay negocio** — eso lo paga un bono del Tesoro sin infraestructura,
   sin riesgo de ejecución y sin ocupar el tiempo de nadie. Si ninguna config
   cumple las tres → **MUERTO**.

2. **Le gana a no hacer nada.** Sharpe estrictamente mayor que el del 60/40
   **y** MaxDD no peor que el del 60/40, en el mismo período y con los mismos
   costos. Si empata o pierde contra una cartera pasiva que no requiere ni bot
   ni VPS ni decisiones → **MUERTO**. Esta es la vara que de verdad importa.

3. **Estabilidad temporal.** CAGR positivo en **ambas mitades** del período
   (2006-2016 y 2016-2026), y la zona ganadora del grid no salta de lugar entre
   mitades (al menos 2 de las top-5 configs coinciden). Si el óptimo salta →
   **MUERTO**. Es el criterio que mató a EXP-01, al lado SHORT y a media tesis.

4. **Walk-forward.** Ventanas out-of-sample rodantes: **≥60% positivas**. Si
   no → **MUERTO**.

5. **Costos.** Con costos al **triple**, conserva **>50% del CAGR**. Si el edge
   depende de fees finos → **MUERTO**.

6. **Ruina.** Bootstrap por bloques (5.000 años sintéticos): probabilidad de
   perder ≥50% del capital **< 5%**. Si no → **MUERTO**. Es el criterio que
   mató a ALT-05 con 68%.

**Para pasar hay que cumplir 1-6 completos. Cumplir 5 de 6 es MUERTO, no
"casi".**

7. **Capacidad** (informativo, no mata): ¿funciona con $10.000 en ETFs sin
   apalancamiento? Define el vehículo, no la validez.

## Costos asumidos

**0,03% por lado** (comisión ~0 en brokers modernos + medio spread típico de un
ETF líquido). Es ~2,3× menos que el 0,07% de cripto, y es realista: SPY tiene
spread de 1 centavo sobre ~$600. El criterio 5 lo estresa al triple igual.

## Cableado temporal

Se reusa el motor de `patio_de_recreo/lab.py`, ya validado en ALT-05 con 18
tests (sin look-ahead, costos vs turnover, drift de pesos). Dos cambios
declarados: **252 días hábiles** por año en vez de 365 (los mercados
tradicionales cierran los fines de semana) y el costo de arriba.

La señal de la barra `t` se aplica al retorno de `t+1`. La volatilidad para el
escalado se mide con datos hasta `t-1`. Nunca se usa el día que se opera.

## Qué NO se prueba acá, y por qué

- **Vender volatilidad / opciones**: es fuente 3 legítima, pero la versión
  segura (calls cubiertas) capa exactamente las colas alcistas de las que vive
  el trend, y la versión sin cubrir tiene el perfil de ruina que mató a ALT-05.
  Descartada por diseño, no por falta de ganas.
- **Cualquier cosa de fuente 2** (order flow, on-chain, sentiment, ML sobre
  microestructura, arbitrajes): el proyecto ya demostró tres veces que esa
  puerta está cerrada para el retail. No se vuelve a golpear.
- **Carry de forex**: es fuente 1 y es legítimo, pero requiere series de tasas
  de interés que el proyecto no tiene y cuya calidad no puedo verificar hoy.
  Queda anotado como pendiente honesto, no probado ni descartado.

## Resultados (corrido 07/09/2026)

**Universo**: SPY, EFA, IEF, TLT, GLD, DBC | 2006-02-06 → 2026-09-04 |
20,6 años, 5.178 ruedas | 45 configuraciones.

### La premisa de partida se confirmó

Lo primero que hay que decir es que **la hipótesis sobre los datos era correcta**.
Correlación de retornos diarios contra SPY: TLT **−30%**, IEF **−29%**, GLD **+7%**.
En cripto todo contra todo daba 0,8-0,9. La materia prima para diversificar
existe afuera y no existía adentro. Eso no estaba en duda después de correr:
está en la tabla de correlaciones y es un hecho del mercado.

Lo que falló es que esa materia prima se convierta en un negocio.

### Criterio por criterio

| # | Criterio | Resultado |
|---|---|---|
| 1 | Sharpe ≥0,8 Y MaxDD ≤25% Y CAGR ≥8% | **PASA** — 2 de 45 configs |
| 2 | Le gana al 60/40 | **PASA** — Sharpe 0,811 vs 0,800; MaxDD −23,5% vs −30,0% |
| 3 | Estabilidad temporal | **PASA** — mitad 1 +8,91%, mitad 2 +12,77% |
| 4 | Walk-forward ≥60% | **PASA** — 85% de 20 ventanas anuales |
| 5 | Costos ×3 | **PASA** — conserva 82% del CAGR |
| 6 | P(ruina) <5% | **PASA** — 0,00% |

Ganador: **momentum transversal a 6 meses, los 2 mejores activos** (`M2 mom6m k2`).
CAGR 10,5% | Sharpe 0,81 | MaxDD −23,5% | 20,6 años.

**Los seis criterios firmados se cumplen.** Es la primera mecánica en la historia
del proyecto que lo logra. Y sin embargo está muerta, por lo que sigue.

### Los ataques que el pre-registro NO cubría

Pasar los criterios propios no es evidencia suficiente cuando uno mismo los
escribió. Cuatro ataques después de ver los resultados:

**A — ¿Pico aislado o meseta?** *Sobrevive, con matiz.* 15 de 40 configs de la
vecindad tienen Sharpe ≥0,70, y la familia k=3-4 es consistentemente buena. Pero
el punto exacto que ganó (6 meses, k=2) tiene vecinos peores (5m k2 = 0,67;
7m k2 = 0,72): **el ganador puntual es suerte; la familia es real.**

**B — ¿Es la estrategia o es el activo?** *NO sobrevive.* La estrategia pasa el
55% de los días en SPY y el 40% en oro. Comparada contra simplemente tener esos
dos y no hacer nada:

| | CAGR | Sharpe | MaxDD |
|---|---|---|---|
| Estrategia (rota entre 6) | 10,54% | 0,81 | **−23,5%** |
| **Hold de SPY + oro** | **11,62%** | **0,87** | −32,5% |

Toda la maquinaria —rotación, señales, bot, VPS— termina con **menos retorno y
menos Sharpe** que comprar mitad S&P y mitad oro una vez. Lo único que compra
son 9 puntos menos de caída máxima.

**C — ¿Le gana a lo que ya corre?** *No.* El trend de cripto del VPS da CAGR
31,1% con Sharpe 1,18 y MaxDD −25,4%. Con el asterisco enorme de que son 6 años
del mejor período de su clase de activo, contra 20,6 que incluyen 2008, 2020 y
2022. Pero aún descontando eso, no hay comparación de Sharpe.

**D — ¿De dónde sale realmente el rendimiento?** *Del oro, y del período.* Este
es el que mata:

| | Con oro | Sin oro |
|---|---|---|
| CAGR | 10,54% | 7,06% |
| Sharpe | **0,81** | **0,59** |

Y separando por época, con la vara del criterio 2 al lado:

| 2006-2019 (14 años) | CAGR | Sharpe |
|---|---|---|
| momentum 6m k2 | 8,00% | 0,66 |
| **60/40** | **9,02%** | **0,89** |

**En los primeros 14 años el 60/40 le gana en CAGR y en Sharpe.** Toda la ventaja
de la estrategia vive en 2020-2026, y específicamente en el oro, que rindió 16,8%
anual desde 2020 y **32,8% anual en 2024-2026**. Cualquier cosa que haya tenido
oro en esa ventana se ve bien.

### El hueco en mi propio pre-registro

El criterio 3 pedía **CAGR positivo en ambas mitades**. Eso lo cumplió. Pero
debió pedir lo que de verdad importaba: **que la VENTAJA sobre el 60/40 fuera
estable en ambas mitades** — y no lo es, no existe antes de 2020.

Es exactamente el patrón "salto de zona" que mató a EXP-01 y al lado SHORT,
disfrazado de otra cosa: el criterio verificaba estabilidad del retorno absoluto
en vez de estabilidad del edge. **Un criterio mal escrito deja pasar lo que
debía matar**, y el que lo escribió fui yo, con la misma disciplina de firmar
antes pero con menos puntería que ALT-05.

Queda anotado para cualquier experimento futuro: **el criterio de estabilidad
tiene que aplicarse a la ventaja contra la vara, nunca al resultado absoluto.**

## Veredicto (cerrado 07/09/2026)

**MUERTO.** Cumple los seis criterios firmados y muere igual en los ataques: no
le gana al hold de SPY+oro (ataque B), su ventaja no existe antes de 2020
(ataque D), y depende de un activo en un rally histórico.

**Lo que se aprendió, que no es poco:**

1. **El trend absoluto —lo que corre en el VPS— NO funciona fuera de cripto.**
   Sus tres versiones (trend50/100/200) quedan con Sharpe 0,68-0,76, por debajo
   del 60/40. Y tiene sentido: el trend absoluto brilla cuando el activo puede
   caer 76% y no volver — te saca antes. Los bonos del Tesoro y el S&P 500 no
   hacen eso. **La mecánica no es buena en abstracto: es buena para activos que
   se derrumban.** Es la mejor explicación que apareció de por qué la estrategia
   del bot funciona donde funciona.

2. **El 60/40 es una vara mucho más dura de lo que parece**: Sharpe 0,80 en 20
   años y 0,89 en 2006-2019. Le gana a 40 de las 45 configuraciones probadas. La
   cartera pasiva que no necesita bot, VPS, ni decisiones es un rival serio, y
   conviene recordarlo antes de construir cualquier cosa.

3. **El oro es el diversificador que la cartera clásica ignora.** Correlación
   +7% con acciones. Sacarlo del universo baja el Sharpe de 0,81 a 0,59. No es
   una estrategia — es una observación sobre construcción de carteras.

4. **La reducción de drawdown es real aunque el edge no lo sea.** −23,5% contra
   −32,5% del hold y −55,2% del S&P solo. Si algún día el objetivo fuera
   "aguantar sin vender" y no "ganarle al mercado", esto tiene algo que decir.
   Pero eso no es lo que se preguntó acá.

5. **Cuánto vale afuera, en plata**: la mejor config supera al 60/40 en 1,8
   puntos de CAGR. Con $10.000 son $180 al año, de los cuales el VPS se lleva
   $72. Con $1.000 la diferencia es $18 al año contra $72 de costo: **negativo.**
   La conclusión de escala es la misma que en cripto.

**Sobre la pregunta que originó todo** ("¿hay algo fuera de cripto que rinda?"):
la respuesta medida es que las mecánicas sistemáticas accesibles al retail
afuera rinden entre 6% y 11% anual, que es aproximadamente lo que rinde comprar
un índice y esperar — con más pasos, más costos y más cosas que se pueden
romper. La diversificación real existe y es medible, pero **no se convierte en
edge: se convierte en menos drawdown**, que es un producto distinto del que se
estaba buscando.

