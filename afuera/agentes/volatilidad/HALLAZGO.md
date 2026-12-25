# VOLATILIDAD — la prima de riesgo de volatilidad (VRP)

> Corrido el 07/09/2026. 87 configuraciones, 9 ataques, 15,5 años negociables
> más 33 años de diagnóstico. **Veredicto: MUERTO.**

## Hipótesis

La volatilidad implícita excede sistemáticamente a la realizada porque la gente
paga de más por protección. Es **fuente 3** —cobrar por asumir un riesgo que
otros no quieren— y es una de las anomalías mejor documentadas de las finanzas.
Si el proyecto nunca la probó, había que probarla.

**Spoiler del método**: la anomalía es real y se midió. Lo que no existe es el
negocio.

---

## Lo primero: dos trampas en los datos, antes de backtestear nada

Esto no es preámbulo. Es la mitad del hallazgo.

### Trampa 1 — SVXY no es un instrumento, son dos pegados

| Período | Beta de SVXY contra VIXY | n |
|---|---|---|
| 2011-10 → 2018-02 | **−1,000** | 1.592 |
| 2018-04 → 2026-09 | **−0,501** | 2.120 |

ProShares le cambió el mandato después del desastre de febrero de 2018.
Backtestear "SVXY 2011-2026" es backtestear una quimera: un producto que nunca
existió con ese perfil de riesgo en todo el período. Es medir a un boxeador al
que le cambiaron de categoría después del KO.

Por eso acá el short vol se construye **sintético a apalancamiento constante**
(−1x, −0,5x y −0,3x diarios sobre VIXY), no con la serie de SVXY.

### Trampa 2 — los cierres MIENTEN sobre febrero de 2018, y a favor

| Semana del 2 al 9 de feb 2018 | Resultado |
|---|---|
| SVXY real (el −1x que existía) | **−91,1%** |
| Sintético −1x sobre cierres de VIXY | −53,2% |
| Peor día real | **−83,0%** |
| Peor día del sintético | −34,2% |

En días ordinarios el sintético sigue a SVXY con 0,159 pp de error diario: es
fiel. Pero el 5 de febrero los futuros de VIX se dispararon ~96% **entre las
16:00 y las 16:15**, y los fondos de vol se rebalancean contra ese settlement,
no contra la pantalla. El fondo tuvo que recomprar en el pico, después del
cierre.

**Consecuencia**: todo número de este informe está calculado con un short vol
que subestima la única catástrofe real de la muestra en 38 puntos. Los
resultados de abajo son la versión GENEROSA. Y aun así muere.

### Trampa 3 — no hay 2008

La historia negociable empieza en 2011 porque antes no existe ningún vehículo de
vol con mandato estable. Para un short vol, no tener 2008 no es un detalle: es
no tener el peor evento de volatilidad de la era moderna. Se atacó aparte
(sección F).

---

## Universo, ventana y costos

| | |
|---|---|
| Ventana | 2011-01-05 → 2026-07-17 · **3.904 ruedas · 15,5 años** |
| Corte final | Yahoo deja de publicar `^VIX3M` el 17/07/2026. Se corta ahí en vez de arrastrar la última señal 7 semanas |
| Señales | `^VIX`, `^VIX3M`, `^VIX9D`, `^VVIX`, vol realizada del SPY (10/21/63d), VRP en nivel y en ratio |
| Activos | sintéticos −1x/−0,5x/−0,3x sobre VIXY, VIXY (long vol), SPY, TLT |
| Costos | **0,10% por lado** en vehículos de vol, 0,03% en SPY/TLT |
| Cableado | señal cerrada en `t`, aplicada al retorno de `t+1`. Sin look-ahead |

`^VIX` se usa **solo como señal**. No es invertible y en ningún momento se lo
trata como activo.

---

## Resultados: las 87 configuraciones

### Lo que ganó en términos brutos

| Estrategia | CAGR | Vol | Sharpe | MaxDD | **Peor día** |
|---|---|---|---|---|---|
| **2. TS<1,00 short vol 1x** | **31,1%** | 59,3% | 0,77 | −64,1% | **−33,6%** |
| 2. TS<1,00 short vol 1x (suav 5) | 26,5% | 62,6% | 0,71 | −80,7% | −43,1% |
| 3. VRP>0 short vol 1x | 22,4% | 63,5% | 0,65 | −85,9% | −43,1% |
| 2. TS<1,00 short vol 0,5x | 19,2% | 29,7% | 0,74 | −36,8% | −16,9% |
| 1. hold short vol 1x | 18,2% | 69,8% | 0,61 | **−91,8%** | −43,1% |
| *VARA 60/40* | *10,0%* | *10,4%* | ***0,97*** | *−27,3%* | *−5,5%* |
| *VARA hold SPY* | *14,0%* | *17,1%* | *0,86* | *−33,7%* | *−10,9%* |

**CAGR 31,1% es el número más alto que produjo esta exploración.** También es el
que tiene una caída del 64% y un día del −34% que en la realidad fue del −83%.

De las **75 configuraciones que contienen short vol**: peor día mediano −17,2%,
MaxDD mediano −46,0%, y solo 2 tienen MaxDD mejor que −25%.

### El term structure funciona — y ese es el problema

La señal clásica `VIX/VIX3M` no es humo: filtrar por contango sube el CAGR de
18,2% (comprar y esperar) a 31,1%. Está pasando algo real.

Pero mirá **por qué** funciona:

| Umbral | % días dentro | CAGR | Sharpe | MaxDD | Peor día |
|---|---|---|---|---|---|
| TS < 0,90 | 58,6% | 12,5% | 0,50 | −66,5% | −25,1% |
| TS < 0,96 | 83,5% | 18,7% | 0,60 | −67,6% | −33,6% |
| **TS < 1,00** | **92,3%** | **31,1%** | **0,77** | −64,1% | −33,6% |
| TS < 1,01 | 93,7% | 31,5% | 0,77 | **−79,9%** | **−43,1%** |
| TS < 1,05 | 97,2% | 34,2% | 0,80 | −77,3% | −43,1% |
| sin filtro | 100% | 18,2% | 0,61 | −91,8% | −43,1% |

El filtro está fuera del mercado el **7,7% de los días**. Todo el aporte viene de
un puñado de salidas. Y un centésimo de umbral —de 1,00 a 1,01— es la diferencia
entre esquivar el día de −43% y comérselo.

---

## Los ataques

### A — A igual riesgo contra el 60/40 (la comparación que importa)

Todo llevado a la volatilidad del 60/40 (10,37%):

| Estrategia | Factor | **CAGR** | Sharpe | MaxDD | Peor día |
|---|---|---|---|---|---|
| **VARA 60/40** | 1,000 | **10,00%** | 0,973 | −27,3% | −5,5% |
| hold SPY | 0,608 | 8,68% | 0,856 | −21,6% | −6,6% |
| short vol TS<1 (1x) | **0,175** | **7,66%** | 0,765 | −13,3% | −5,9% |
| short vol TS<1 (0,5x) | 0,349 | 7,41% | 0,743 | −13,8% | −5,9% |
| hold short vol 1x | 0,149 | 5,94% | 0,610 | −24,7% | −6,4% |

El CAGR de 31,1% se evapora a **7,66%** cuando se lo lleva al riesgo del 60/40,
porque para igualar el riesgo hay que tener **17,5% de la posición y el resto en
efectivo**. Pierde por 2,3 puntos contra una cartera que no necesita bot.

Y el factor 0,175 es **ex-post**: nadie sabía en 2011 cuál iba a ser la
volatilidad de la estrategia. La versión implementable, con vol targeting en
tiempo real, es peor todavía:

| Versión | CAGR | Sharpe |
|---|---|---|
| escalado ex-post a 10,37% (tramposo) | 7,66% | 0,77 |
| **vol targeting REAL a 10%** | **6,02%** | **0,60** |
| vol targeting REAL a 15% | 8,69% | 0,60 |

### B — Estabilidad de la ventaja, mitad por mitad

Ventaja sobre el 60/40 en puntos de CAGR **a igual riesgo** (no el retorno
absoluto: ese es el hueco que el `REGISTRO.md` se auto-detectó y que acá no se
repite):

| | mitad 1 (2011→2018) | mitad 2 (2018→2026) |
|---|---|---|
| short vol TS<1 (1x) | **−3,20** | **−3,02** |
| short vol TS<1 (0,5x) | −3,39 | −3,30 |
| hold short vol 1x | −4,65 | −4,65 |
| SPY + 5% long vol si TS>1,05 | −3,31 | +1,43 |

Notablemente estable... en perder. El short vol pierde ~3 puntos contra el 60/40
en las dos mitades por igual. El seguro de long vol es lo contrario: la única
ventaja que aparece está toda en la segunda mitad, que es exactamente el patrón
"salto de zona" que mató a EXP-01 y al lado SHORT.

### C — El peor día

| Estrategia | Peor día | Fecha | Los 5 peores |
|---|---|---|---|
| short vol TS<1 (1x) | −33,6% | 2020-06-11 | −33,6 / −25,0 / −24,1 / −24,0 / −20,8 |
| hold short vol 1x | −43,1% | 2024-08-05 | −43,1 / −39,1 / −34,2 / −33,6 / −27,4 |
| 60/40 | −5,5% | 2020-03-12 | −5,5 / −5,3 / −4,4 / −4,0 / −3,7 |
| hold SPY | −10,9% | 2020-03-16 | −10,9 / −9,6 / −7,8 / −6,5 / −5,9 |
| **SVXY real** | **−83,0%** | **2018-02-06** | — |

### D — Bootstrap por bloques: 5.000 años sintéticos

| Estrategia | DD p90 | ret p5 | **P(perder 50%)** | P(año negativo) |
|---|---|---|---|---|
| short vol TS<1 (1x) | −60,1% | −48,6% | **25,5%** | 28,6% |
| hold short vol 1x | −76,2% | −69,0% | **45,0%** | 36,3% |
| short vol TS<1 (0,5x) | −34,9% | −24,6% | 0,5% | 24,1% |
| 60/40 | −14,5% | −6,2% | 0,0% | 15,0% |
| hold SPY | −22,2% | −11,7% | 0,1% | 16,9% |

**Uno de cada cuatro años sintéticos pierde la mitad del capital** en la versión
que dio 31% de CAGR. La vara del proyecto es 5%. Está 5 veces afuera —y con el
sintético generoso, que se come 38 puntos de febrero 2018.

### E — El retorno vive en un puñado de días

Retorno total del período, sacando los N mejores días:

| Estrategia | total | sin top-5 | sin top-10 | sin top-20 |
|---|---|---|---|---|
| short vol TS<1 (1x) | 6.586% | 3.435% | 1.935% | **687%** |
| hold short vol 1x | 1.236% | 507% | 229% | **14%** |
| 60/40 | 339% | 247% | 202% | 145% |
| hold SPY | 667% | 419% | 304% | 178% |

20 días de 3.904 (el 0,5%) contienen el 90% del resultado. Y no son días
cualesquiera: son los rebotes violentos **inmediatamente después** de los
derrumbes. Para cobrarlos hay que estar adentro justo cuando más miedo hay.

### F — El agujero de 2008: la anomalía SÍ existe

VRP = VIX en `t` menos la volatilidad realizada de los 21 días siguientes.
Diagnóstico ex-post, no una señal. **1993 → 2026, 8.437 días:**

| | |
|---|---|
| VRP medio | **+3,67 puntos de vol** |
| Mediana | +4,38 |
| Días con VRP > 0 | **83,3%** |
| 1990-2010 (fuera de la muestra negociable) | **+3,71** |
| 2011-2026 (dentro) | **+3,62** |
| **2008 solo** | **−2,41** |

Esto es lo más limpio que encontró la exploración: **la prima existe, es grande,
y es estable a lo largo de 33 años dentro y fuera de la muestra**. No es un
artefacto del período 2011-2026.

Y el único año con prima negativa en tres décadas es **2008 — el único que el
backtest no puede contener**, porque no existía el vehículo.

### G — Sesgo de supervivencia

XIV (Credit Suisse, −1x) tenía ~USD 1.900 millones el 5 de febrero de 2018 y fue
liquidado. **No está en Yahoo: no hay serie que descargar.** El backtest solo
puede usar a los que sobrevivieron, y SVXY sobrevivió porque le bajaron el
apalancamiento a la mitad *después* del golpe.

### H — Sensibilidad al umbral

Ver la tabla de arriba. Entre TS<1,00 y TS<1,01 hay un centésimo, y está la
diferencia entre −33,6% y −43,1% de peor día. El resultado no es monótono
(1,02 baja a 25,4%, 1,05 sube a 34,2%): es ruido alrededor de una frontera.

### I — Demora de ejecución: el golpe de gracia

| Demora | CAGR | Sharpe | MaxDD | Peor día |
|---|---|---|---|---|
| **0 días (el backtest)** | **31,1%** | 0,77 | −64,1% | −33,6% |
| **1 día** | **15,7%** | 0,56 | **−86,2%** | −43,1% |
| 2 días | 27,9% | 0,73 | −76,5% | −43,1% |
| 3 días | 23,9% | 0,67 | −82,1% | −43,1% |

**Un solo día de demora se lleva el 49% del CAGR** y lleva la caída máxima a
−86%. Que 2 días sea mejor que 1 confirma que no hay una propiedad acá: hay
ruido alrededor de fechas puntuales.

En los tres desastres, el tramo completo con el sintético:

| | sin demora | 1 día tarde | 2 días tarde |
|---|---|---|---|
| FEB 2018 | −13,6% | **−43,2%** | −41,3% |
| MAR 2020 | −18,4% | −26,2% | −24,5% |
| AGO 2024 | −24,0% | **−56,7%** | −47,8% |

### El detalle que decide todo: el filtro zafó por UN día

| Fecha | TS | ¿Expuesto? | Short vol sintético | SVXY real |
|---|---|---|---|---|
| 2018-02-01 | 0,915 | **sí** | +3,1% | +3,0% |
| 2018-02-02 | **1,016** | **sí** | −13,6% | −13,2% |
| 2018-02-05 | 1,327 | no | −34,2% | −32,0% |
| 2018-02-06 | 1,262 | no | +3,2% | **−83,0%** |

El 2 de febrero la curva se dio vuelta (1,016) y la estrategia salió **para el
día siguiente**. Esquivó el −83% por 24 horas.

Agosto 2024 es peor: el 2 de agosto TS cerró en **1,002**. Dos milésimas por
encima de la frontera. Con 0,999 la estrategia se comía el −43,1% del 5 de
agosto.

**Eso no es gestión de riesgo. Es un cara o cruz que salió bien dos veces.**

### El único candidato que le ganó al 60/40 — y cómo murió

Tres configuraciones de 87 superan el Sharpe del 60/40: mezclas de 10-20% de
short vol filtrado dentro de una cartera 60/40. A igual riesgo:

| Mezcla | CAGR a igual riesgo | Ventaja total | mitad 1 | mitad 2 | t-stat |
|---|---|---|---|---|---|
| 10% short vol 1x + 90% del 60/40 | 10,42% | +0,42 | **−0,15** | +0,07 | 2,43 |
| 10% short vol 0,5x + 90% del 60/40 | 10,35% | +0,36 | +0,09 | +0,10 | **1,64** |
| 20% short vol 0,5x + 80% del 60/40 | 10,27% | +0,27 | **−0,34** | **−0,09** | 1,72 |
| *VARA 60/40* | *10,00%* | — | — | — | — |

Muere tres veces:

1. **La ventaja no es estable.** La de mejor t-stat es negativa en la primera
   mitad; la que es positiva en ambas mitades tiene t = 1,64 (no significativo);
   la tercera es negativa en las dos mitades pese a dar positivo en el total —
   artefacto de composición.
2. **Con costos al triple desaparece entera**: 9,89% y 9,79% contra 10,00% del
   60/40. Queda **por debajo de la vara**. El criterio 5 del proyecto pide
   conservar >50% de la ventaja; acá se conserva menos que nada.
3. **Es plata que no existe.** +0,36 puntos sobre USD 10.000 son **USD 36 al
   año**. El VPS cuesta USD 72.

---

## VEREDICTO: **MUERTO**

| # | Criterio | Resultado |
|---|---|---|
| 1 | Le gana al 60/40 a igual riesgo | **NO** — 7,66% contra 10,00% |
| 2 | Ventaja estable en ambas mitades | **NO** — −3,20 y −3,02 puntos |
| 3 | Sobrevive costos ×3 | **NO** — la única ventaja se da vuelta |
| 4 | P(perder 50%) < 5% | **NO** — **25,5%**, y con datos generosos |
| 5 | Robusto a demora de 1 día | **NO** — se lleva el 49% del CAGR |
| 6 | Robusto al umbral | **NO** — un centésimo cambia el peor día 10 puntos |

**Ninguna de las 87 configuraciones sobrevive.** El mejor número bruto (CAGR
31,1%, Sharpe 0,77) es también el que tiene 25,5% de probabilidad de perder la
mitad del capital, y está calculado con un instrumento sintético que subestima
la única catástrofe real de la muestra en 38 puntos porcentuales.

## Por qué murió, que es lo que vale

**No murió porque la anomalía no exista.** Existe: +3,67 puntos de vol de prima
media, 83,3% de días positivos, estable a lo largo de 33 años, dentro y fuera de
la muestra. De todo lo que probó este proyecto —incluido lo que corre en el
VPS— esta es **la anomalía mejor documentada empíricamente**.

Murió por tres razones, y las tres son de la misma familia:

1. **La prima se cobra en cuotas chicas y se paga de golpe.** El VRP paga ~3,7
   puntos de vol por mes durante años, y devuelve todo en un día. Con
   apalancamiento −1x el peor día real fue −83%. Ninguna cantidad de prima
   mensual compensa un instrumento que puede ir a cero antes de que puedas
   reaccionar.

2. **El único freno disponible depende de reaccionar más rápido de lo que se
   puede.** El term structure funciona —eso es real— pero esquivó febrero 2018
   por un día y agosto 2024 por dos milésimas de umbral. Un día de demora se
   lleva la mitad del retorno y lleva la caída a −86%. Una defensa que exige
   ejecución perfecta en la fecha exacta no es una defensa: es una apuesta.

3. **Bajar el apalancamiento hasta que el riesgo sea tolerable mata el
   retorno.** A −0,5x la P(ruina) baja a 0,5%, pero el CAGR a igual riesgo queda
   en 7,41% contra 10,00% del 60/40. La prima es real y aun así no alcanza para
   pagar el riesgo que hay que asumir para cobrarla. **Eso no es una
   ineficiencia: es un precio justo.** El mercado le cobra al vendedor de
   seguros exactamente lo que vale el seguro.

**El VRP es la primera anomalía del proyecto que se confirma empíricamente y
muere igual.** Las anteriores murieron porque la señal no estaba o se había
evaporado. Esta está, es grande y es persistente — y el vehículo para cobrarla
se come más de lo que paga. Es fuente 3 legítima, correctamente identificada, y
correctamente valuada por el mercado.

### Sobre el pre-registro de `REGISTRO.md`

El registro decía que no se iba a probar vender volatilidad porque "la versión
sin cubrir tiene el perfil de ruina que mató a ALT-05". **Ese descarte por
teoría era correcto y ahora está medido**: P(ruina) = 25,5% contra el 68% de
ALT-05. Mismo diagnóstico, ahora con número.

Lo que el registro no anticipaba, y es lo que esta corrida agrega:
**la prima subyacente sí existe**. El descarte era correcto por el motivo
correcto (el vehículo), no porque la anomalía fuera falsa.

## ¿Vale seguir tirando de este hilo?

**No para vender volatilidad.** El lado corto está cerrado por riesgo de cola, y
cerrarlo con apalancamiento bajo lo deja por debajo de una cartera pasiva.

Hay **un hilo suelto medido acá que no es del lado corto**, y por honestidad hay
que anotarlo aunque no lo salve nada:

> `SPY + 5% de long vol cuando TS > 1,05` da CAGR 13,9% / Sharpe 0,91 / MaxDD
> −26,4%, contra 14,0% / 0,86 / −33,7% de tener SPY y no hacer nada. **Compra
> 7 puntos de caída máxima por 0,1 punto de CAGR.**

Pero **muere por el mismo criterio que todo lo demás**: su ventaja es −3,31
puntos en la primera mitad y +1,43 en la segunda. Existe solo desde 2018. Es el
patrón "salto de zona" otra vez, y el registro ya dejó escrito que estabilidad
del retorno absoluto no es estabilidad de la ventaja.

Y es el mismo producto que ya había aparecido en `EXPLORACION_LIBRE.md`: menos
drawdown, no más plata. Si algún día el objetivo pasa a ser "aguantar sin
vender", esto tiene algo que decir. Para "ganar más", no.

---

## Archivos

| | |
|---|---|
| `bajar.py` | descarga y audita el universo de volatilidad |
| `auditar.py` | las series contienen feb-2018 y mar-2020? el cambio de mandato de SVXY |
| `instrumentos.py` | sintéticos a apalancamiento constante + señales; audita cuánto miente el sintético |
| `correr.py` | el grid de 87 configuraciones → `resultados.csv` |
| `atacar.py` | ataques A-G → `ataque_*.csv` |
| `verificar.py` | el filtro y los tres desastres; ex-post vs implementable |
| `fragilidad.py` | sensibilidad al umbral y a la demora → `fragilidad_*.csv` |
| `curvas_principales.csv` | curvas de equity de la vara y los dos candidatos |
