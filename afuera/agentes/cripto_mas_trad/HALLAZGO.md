# Cripto + tradicional — el hueco que el proyecto nunca tocó (07/09/2026)

> El proyecto exploró cripto por un lado (`patio_de_recreo/`, BTC+ETH) y mercados
> tradicionales por el otro (`afuera/`, seis clases de activo), y **nunca los
> combinó**. Es un hueco de método, no de esfuerzo: la razón entera de
> diversificar es juntar cosas que no se mueven juntas, y BTC contra bonos del
> Tesoro se mueve con correlación cero.
>
> **Resultado corto: la mezcla es lo primero en ~1.600 corridas que le gana al
> 60/40 a igual riesgo en TODOS los cortes, incluido el que saca los dos bulls
> de cripto. Y la construcción ganadora no es la que decía la hipótesis: es la
> más tonta posible.**

---

## 1. Qué se midió y con qué

| | |
|---|---|
| Universo A | BTC + SPY, EFA, IEF, TLT, GLD, DBC — **2014-09-17 → 2026-09-04**, 3.010 ruedas = **11,9 años** |
| Universo B | + ETH — 2017-11-09 → 2026-09-04, 2.216 ruedas = 8,8 años |
| Vara | 60/40 (SPY 60% / TLT 40%), construida con los mismos datos y los mismos costos |
| Costos | **0,03% por lado en ETFs, 0,07% en cripto**, cobrados por activo (no promediados). *Nota 02/11/2026: el 0,07% de cripto es el fee de futuros; operando spot es 0,12%. El ataque H ya lo cubre: con los costos al triple, la caja cripto pasa de 40,0% a 39,0%.* |
| Motor | `afuera/lab.py` con un solo cambio: costo por activo. `motor.test_paridad_local()` verifica que con costo uniforme reproduce `lab.simular` **bit a bit** |

**Alineación temporal, declarada**: cripto cotiza los 7 días, las bolsas 5.
Exigir que todos coticen el mismo día deja solo ruedas hábiles, y el retorno del
lunes de BTC contiene el fin de semana entero. Es el retorno que efectivamente
cobrás, pero hace al lunes más volátil que el resto.

### La sexta aparición del patrón del proyecto

Ese detalle escondía un error serio, y lo escribí yo. **La media móvil de 200 se
calcula sobre FILAS, no sobre días.** Al alinear a ruedas hábiles, "200" pasan a
ser **280 días de calendario**: la caja de cripto de la mezcla no era el trend
que corre en el VPS, era uno más lento. La misma estrategia desde 2020-06 daba
28,2% con calendario de 7 días y **12,3%** con el de 5. No es ruido: es otra
estrategia.

Es la sexta vez que aparece el mismo patrón en este proyecto — el SL del
min_hold, el funding predicho, los SHORTs fantasma, el universo del carry, el
vol targeting que cancelaba el apalancamiento: *la herramienta mide algo
distinto de lo que dice medir*. Se detectó porque el bloque 6 comparaba a
propósito los dos calendarios.

**Corrección** (`correccion.py`): la caja de cripto se calcula sobre la serie
completa de 7 días, con media de 200 días reales y anualizando con 365, y recién
después se lee su valor en ruedas hábiles. Es literalmente lo que pasaría: el
bot de cripto decide todos los días, incluido el sábado; la cuenta de ETFs solo
se toca de lunes a viernes. Muestrear la curva de capital no pierde nada — el
producto de los cocientes telescopea. **Todos los números de este documento son
post-corrección.**

---

## 2. La premisa: ¿la correlación baja existe? Sí, pero se está muriendo

Correlación de **retornos diarios** de BTC contra cada activo:

| Período | SPY | QQQ | EFA | TLT | IEF | GLD | DBC | HYG |
|---|---|---|---|---|---|---|---|---|
| 2014-2017 | **0,02** | 0,03 | 0,01 | −0,01 | 0,00 | 0,00 | 0,00 | 0,00 |
| 2018-2019 | **0,00** | 0,01 | 0,04 | −0,02 | −0,02 | 0,10 | 0,00 | −0,04 |
| 2020-2021 | **0,34** | 0,34 | 0,36 | −0,07 | −0,09 | 0,16 | 0,22 | 0,24 |
| 2022-2023 | **0,45** | 0,47 | 0,42 | 0,05 | 0,09 | 0,13 | 0,09 | 0,40 |
| 2024-2026 | **0,38** | 0,37 | 0,31 | −0,05 | −0,05 | 0,17 | 0,07 | 0,30 |
| **Todo** | **0,23** | 0,23 | 0,21 | −0,02 | −0,01 | 0,10 | 0,07 | 0,17 |

Con retornos **mensuales** (el horizonte que le importa a una cartera) es peor:
0,34 en 2014-2017, **0,55** en 2020-2021, **0,54** en 2022-2023, 0,47 en
2024-2026.

Y la que de verdad importa, **solo los días del peor 5% del S&P**:

| Período | SPY medio | **BTC medio** | corr en pánico | GLD | TLT |
|---|---|---|---|---|---|
| 2014-2017 | −1,9% | **+0,3%** | 0,11 | +0,44% | +0,75% |
| 2018-2019 | −2,5% | **−0,1%** | 0,10 | +0,54% | +0,68% |
| 2020-2021 | −4,0% | **−3,9%** | 0,63 | −0,19% | +1,22% |
| 2022-2023 | −2,8% | **−5,2%** | 0,44 | −0,30% | −0,16% |
| 2024-2026 | −2,2% | **−2,7%** | 0,01 | −0,19% | −0,05% |

**Tres conclusiones, y una es incómoda:**

1. **La correlación baja de BTC contra BONOS es real y se mantuvo**: −0,02
   contra TLT en 12 años, sin tendencia. Esa parte de la premisa está viva.
2. **Contra ACCIONES se murió.** Pasó de 0,02 a 0,45 cuando cripto se
   institucionalizó. La correlación rodante de 1 año está hoy en **0,48**, en el
   percentil 90 de su historia. La materia prima que hizo funcionar esto se está
   agotando **justo cuando el activo se volvió accesible**.
3. **BTC NO es refugio: en el pánico cae MÁS que el S&P.** Desde 2020, cuando el
   S&P hace su peor 5% de días, BTC promedia peor que el S&P. Lo único que
   amortiguó de verdad fueron los bonos, y solo hasta 2021.

Entre sí, cripto sigue siendo un solo activo: **corr(BTC, ETH) = 0,77**.

---

## 3. La tabla que decide: CAGR a igual riesgo que el 60/40, en todos los cortes

Cada estrategia se escala al **mismo nivel de volatilidad anualizada** que el
60/40 de ese mismo tramo. Apalancar cuesta 2% anual sobre la parte prestada;
el efectivo sobrante **no rinde** (supuesto conservador, castiga a lo de
volatilidad alta escalado hacia abajo, que es justo cripto).

| CAGR % a igual riesgo | 2014-16 | 2017-19 | 2020-21 | 2022-26 | **sin bulls** | TODO |
|---|---|---|---|---|---|---|
| **VARA 60/40** | 6,78 | 12,27 | 18,00 | 4,06 | **6,07** | 8,86 |
| PASIVA SPY solo | 4,21 | 8,71 | 13,18 | 9,28 | 7,52 | 8,92 |
| PASIVA SPY+GLD 50/50 | 2,14 | 12,13 | 15,08 | **15,63** | 10,62 | 11,75 |
| PASIVA 60/40 + 10% BTC | 10,24 | 15,53 | 27,37 | 5,36 | 6,80 | 13,11 |
| PASIVA 60/40 + 20% BTC | 9,98 | 13,32 | **28,89** | 5,98 | 6,37 | 13,65 |
| ACTIVA MIX trend200 vt12 | 9,16 | 11,47 | 22,90 | 11,83 | 9,04 | 13,83 |
| ACTIVA MIX trend100 vt12 | 6,51 | 13,92 | 28,06 | 13,69 | 9,60 | 15,24 |
| ACTIVA solo trend-cripto | 15,94 | 12,58 | 10,92 | 11,01 | 12,03 | 14,06 |
| ACTIVA TRAD momXS 6m k2 | −0,77 | 6,32 | 12,35 | 15,12 | 8,16 | 9,31 |
| **MEZCLA 60/40 + 20% trend-cripto** | 16,35 | **17,84** | 20,51 | 8,24 | 11,50 | 15,09 |
| **MEZCLA 60/40 + 30% trend-cripto** | 17,56 | 17,11 | 19,74 | 9,92 | **13,01** | 16,30 |
| **MEZCLA 60/40 + 40% trend-cripto** | **17,67** | 16,05 | 18,30 | 10,97 | **13,52** | **16,51** |

"sin bulls" = se sacan **2017** y **2020-2021** enteros y se empalman los
retornos que quedan (8,9 años).

**Quién le gana al 60/40 en los SEIS cortes:**

| | cortes ganados | peor margen |
|---|---|---|
| MEZCLA 60/40 + 20% trend-cripto | **6/6** | **+2,51 pp** |
| MEZCLA 60/40 + 30% trend-cripto | **6/6** | +1,74 pp |
| MEZCLA 60/40 + 40% trend-cripto | **6/6** | +0,30 pp |
| PASIVA 60/40 + 10% BTC | **6/6** | +0,73 pp |
| PASIVA 60/40 + 20% BTC | **6/6** | +0,30 pp |
| ACTIVA MIX trend100 vt12 | 5/6 | −0,27 pp |
| ACTIVA MIX trend200 vt12 | 5/6 | −0,80 pp |
| ACTIVA solo trend-cripto | 5/6 | −7,09 pp |
| PASIVA SPY+GLD 50/50 | 3/6 | −4,64 pp |
| PASIVA SPY solo | 3/6 | −4,82 pp |

**Es la primera vez en el proyecto que algo pasa esa vara.** Y pasa con margen
en el corte que mató a todo lo anterior: sin los bulls, la mezcla da 13,01%
contra 6,07% del 60/40.

Contra `SPY+GLD 50/50` —la vara que mató al candidato de la ronda anterior de
`afuera/`— la mezcla gana 5 de 6 cortes; pierde solo en 2022-2026 (9,92 vs
15,63), que es el rally del oro. Vale el matiz: **esa vara le gana al 60/40 en
solo 3 de 6 cortes**, o sea que no es un rival estable sino el ganador de una
ventana específica.

---

## 4. La sorpresa: la hipótesis, como estaba escrita, es FALSA

La hipótesis decía *"trend following multi-activo sobre el universo mezclado"*.
Eso **no** es lo que gana. Lo que gana es la construcción más tonta que existe:

> **Caja A**: el 60/40 comprado y rebalanceado.
> **Caja B**: el trend de cripto que ya corre en el VPS, sin tocarlo.
> Dos cuentas separadas que no se hablan, rebalanceadas entre sí cada mes.

| | CAGR | vol | Sharpe | MaxDD |
|---|---|---|---|---|
| Caja A sola (60/40) | 8,9% | 11,1% | 0,82 | −27,3% |
| Caja B sola (trend cripto) | 36,7% | 28,4% | 1,24 | −39,4% |
| **Mezcla 70/30** | **18,0%** | **12,2%** | **1,42** | **−24,2%** |

**El Sharpe de la mezcla es más alto que el de CUALQUIERA de las dos partes.**
Eso es diversificación de verdad, no una ilusión de escala: la correlación entre
las dos cajas es **0,075** (−0,02 en 2014-2019, +0,12 en 2020-2026). Es el único
almuerzo gratis que existe en finanzas y acá se puede medir.

El trend multi-activo conjunto (`MIX`) queda **por debajo** en casi todos los
cortes y falla uno. Tiene sentido: al meter cripto en una canasta equiponderada
con seis ETFs, BTC recibe ~13% del capital y su señal se diluye entre activos
que tienden muchísimo menos. La caja separada le deja a cada mecánica el
universo donde funciona.

**Corolario operativo**: no hay que construir nada nuevo. El bot que ya corre
es la caja B.

---

## 5. Los ataques

### A — Excluyendo los bulls extremos (2017 y 2020-2021)

Ya está en la tabla: 60/40 → 6,07%; mezcla w=30% → **13,01%**; mezcla w=40% →
13,52%. La pasiva "60/40 + 10% BTC" cae a 6,80%, o sea **la ventaja pasiva casi
desaparece sin los bulls, y la del trend no**. Ahí está la diferencia entre las
dos construcciones.

### B — El escenario que decide: ¿y si BTC no repite?

Se le aplica a cripto un lastre anual **antes de calcular las señales** (cambia
el precio, y por lo tanto cambia cuándo el trend compra y vende). En el período
medido BTC hizo **54,0% anual** y SPY 13,8%.

| Escenario | mezcla w=20% | w=30% | w=40% | 10% BTC comprado |
|---|---|---|---|---|
| Tal cual pasó (BTC 54%/año) | +6,23 | +7,44 | +7,65 | +4,25 |
| **BTC rinde como el S&P** (13,8%/año) | +3,88 | **+4,45** | +4,20 | +1,33 |
| **BTC rinde 0%/año durante 12 años** | +2,16 | **+2,15** | +1,49 | **+0,11** |
| **BTC rinde −10%/año** | +1,89 | **+1,87** | +1,20 | **−0,86** |
| **BTC rinde −20%/año** | +1,39 | +1,22 | +0,46 | **−1,93** |

*(ventaja sobre el 60/40 en puntos de CAGR, a igual riesgo)*

**Este es el número más importante del documento.** La versión con trend
mantiene ventaja incluso si BTC pierde 20% anual durante 12 años, porque el
trend se sale y el capital vuelve al 60/40. La versión pasiva —comprar y
sostener un pedazo de BTC— **empata en 0% y pierde en −10%**.

Traducido: *la versión pasiva es una apuesta a que cripto siga subiendo; la
versión con trend es una opción sobre que suba, con el costo acotado.*

Límite declarado: el lastre baja la pendiente pero deja intacta la FORMA del
camino. Sigue habiendo tendencias largas que el trend cosecha. Por eso el
siguiente ataque.

### C — Bootstrap de la trayectoria (300 caminos sintéticos)

Se re-arma el precio de BTC pegando bloques de 63 ruedas sorteados de su propia
historia: misma volatilidad, mismas colas gordas, mismo rendimiento medio, otro
**orden**. Sobre cada camino se corre el trend y se mide la ventaja.

| | mediana | P5 | P95 | **P(ventaja > 0)** |
|---|---|---|---|---|
| mezcla w=20% | +4,98 pp | +1,22 | +8,73 | **98,7%** |
| mezcla w=30% | +5,38 pp | +0,70 | +10,22 | **97,0%** |
| mezcla w=40% | +4,89 pp | −0,37 | +10,33 | 92,7% |
| 10% BTC comprado | +5,63 pp | +1,88 | +9,51 | 98,7% |

El resultado **no depende del camino particular** que tomó BTC. (Este test es
conservador: barajar destruye parte de la autocorrelación de la que vive el
trend. También destruye la correlación real cripto-acciones, que es baja.)

Ojo con la lectura: en el bootstrap la versión pasiva rinde **igual o mejor**,
porque el barajado preserva la deriva de 54% anual. La diferencia entre pasiva y
trend aparece solo cuando se saca esa deriva (ataque B). **Los dos tests hay que
leerlos juntos.**

### D — Walk-forward del reparto (elegir `w` con el pasado)

Entrena 3 años, opera 1, grid abierto 0-100%:

| desde | w elegido | mezcla | 60/40 |
|---|---|---|---|
| 2017-09 | 25% | +16,9% | +8,8% |
| 2018-09 | 25% | +28,0% | +12,7% |
| 2019-09 | 30% | +8,3% | **+18,0%** ✗ |
| 2020-09 | 30% | +29,7% | +16,2% |
| 2021-09 | 25% | −13,4% | −17,1% |
| 2022-09 | 40% | +8,3% | +3,5% |
| 2023-09 | 95% | +70,5% | +25,7% |
| 2024-09 | 75% | +24,5% | +7,8% |

**CAGR fuera de muestra 19,60% vs 8,73% del 60/40, gana 7 de 8 ventanas.**

Con la salvedad honesta: en las últimas dos ventanas el `w` óptimo se fue a 95%
y 75%. Un óptimo que se apoya contra el borde del grid es el patrón que mató al
lado SHORT. Acá importa poco porque **la curva de `w` es una meseta ancha** — de
20% a 60% todo da entre 15,1% y 16,5% —, pero es una señal de que el
entrenamiento reciente pide cada vez más cripto, que es exactamente lo que uno
esperaría de un backtest contaminado por un bull.

### E — Ventanas de 3 años SIN solapar (las únicas contables como observaciones)

| | 60/40 | mezcla 20% | mezcla 30% | MIX trend100 |
|---|---|---|---|---|
| 2014-09 → 2017-09 | 8,9% | 18,4% | 18,8% | 10,4% |
| 2017-09 → 2020-09 | 13,1% | 18,1% | 18,6% | 13,8% |
| 2020-09 → 2023-09 | −0,1% | 4,2% | 6,2% | 15,6% |

**3 de 3.** Que son **tres** observaciones, no treinta. Es la limitación más
dura de todo esto y está en la sección 8.

### F — Costos y operabilidad

En 2014-2016 cripto se operaba en la era Mt.Gox: costos y riesgo de contraparte
muy por encima de 0,07%.

| Período | Costos cripto | mezcla w=30% | 60/40 | ventaja |
|---|---|---|---|---|
| Todo | ×1 | 16,30% | 8,86% | +7,44 pp |
| Todo | ×5 | 15,71% | 8,86% | +6,85 pp |
| **Desde 2017** | ×1 | 14,60% | 9,23% | +5,38 pp |
| **Desde 2017** | ×5 | **13,97%** | 9,23% | **+4,74 pp** |

Sobrevive las dos cosas juntas. El costo de rebalancear entre las dos cuentas
(que el primer pase no cobraba) es de **−0,01 pp anual**: irrelevante.

### G — Ruina

Bootstrap por bloques, 5.000 años sintéticos:

| | P(perder la mitad) | P(año negativo) | caída P90 |
|---|---|---|---|
| 60/40 | 0,00% | 21,6% | −16,3% |
| mezcla w=20% | 0,00% | 13,9% | −15,3% |
| mezcla w=30% | 0,00% | 13,2% | −14,5% |
| mezcla w=40% | 0,00% | **13,2%** | **−13,8%** |

A igual riesgo, la mezcla **baja** la probabilidad de año negativo del 21,6% al
13,2%.

---

## 6. Las otras cosas que se probaron (y lo que dijeron)

### Asignaciones fijas de BTC — el óptimo NO es estable

Es lo que hacen los asesores hoy. CAGR a igual riesgo:

| % de BTC | +1% | +2% | +5% | +10% | +20% |
|---|---|---|---|---|---|
| CAGR | 9,56 | 10,17 | 11,67 | 13,11 | 13,65 |
| Sharpe | 0,88 | 0,93 | 1,05 | 1,17 | 1,21 |

*(60/40 puro: 8,86% / 0,82)*

Sí, mejora el Sharpe. Y **sí, hasta 1% de BTC mueve la aguja** (+0,7 pp de CAGR
con 1% del capital), lo que ya dice cuánto rindió el activo.

Pero el óptimo **salta**: 8% en 2014-2019, 20% en 2020-2021, **25% en
2022-2026**, 18% en el total. La zona ganadora se corre hacia arriba en cada
período, que es el patrón "salto de zona" que mató a EXP-01 y al lado SHORT.
La superficie es plana, así que el daño de elegir mal es chico — pero **no hay
un porcentaje "correcto" derivable de los datos**, solo la constatación de que
más BTC ayudó más cuanto más reciente el período.

### Momentum transversal sobre el universo mezclado — MUERTO

`momXS 6m k2` da 12,63% a igual riesgo en el universo con BTC y **7,44%** en el
que incluye ETH (por debajo del 60/40). Tiene BTC el 56,6% del tiempo: es
básicamente un proxy de tener cripto, con una capa de ruido encima. Inestable
entre universos → muerto.

### Paridad de riesgo con cripto — MUERTO, y por una razón interesante

Le da a BTC un peso medio de **3,32%** (contra 31% a IEF). Con la volatilidad de
cripto, la paridad de riesgo lo trata como una anécdota. Resultado: 9,29% a
igual riesgo contra 8,86% del 60/40 — dentro del ruido. **La mecánica que
reparte "por riesgo" cancela justamente el activo que aportaba el
diversificador.**

### Rebalanceo — menos es más, y no es obvio

| | diario | semanal | mensual | trimestral | anual |
|---|---|---|---|---|---|
| 60/40 puro | 8,86 | 8,68 | 8,85 | **8,97** | 8,65 |
| 60/40 + 5% BTC | 11,88 | 11,78 | 12,17 | **13,46** | 12,90 |
| 60/40 + 10% BTC | 14,85 | 14,84 | 15,42 | **17,65** | 16,75 |
| MIX trend200 vt12 | 14,44 | 16,06 | **17,77** | 15,70 | 16,53 |

Con un activo que tiende fuerte, **rebalancear seguido vende al ganador**: pasar
de diario a trimestral suma 2,8 pp anuales en el 60/40+10% BTC, y en el 60/40
puro no cambia nada. La diferencia es toda del activo de vol alta. Es un
resultado real y va en contra de la intuición de "rebalancear disciplinadamente".

---

## 7. Lo que esto le hace al cuello de botella del proyecto

El `REGISTRO.md` dejó escrito que el problema del bot **no es el retorno: es el
Sharpe de 1,18**, que obliga a esperar años para distinguir señal de suerte.

Usando la convención del proyecto (años = (2,58/Sharpe)²):

| | Sharpe | años para separar señal de suerte |
|---|---|---|
| 60/40 | 0,82 | 9,9 |
| trend de cripto solo (lo que corre hoy) | 1,24 | 4,3 |
| **mezcla 70/30** | **1,42** | **3,3** |

La mezcla **acorta un año la validación** sin cambiar la estrategia ni agregar
un solo parámetro nuevo. Es exactamente la palanca que el pre-registro de
`afuera/` decía estar buscando, y esta vez apareció.

---

## 8. Lo que NO prueba esto (leer antes de mover un peso)

1. **12 años no son 20, y son TRES observaciones.** SPY tiene 20,6 años en este
   mismo estudio; BTC tiene 11,9. En ventanas de 3 años sin solapar hay **tres**.
   Todo lo de arriba descansa sobre tres números. El bootstrap de trayectoria
   ayuda, pero re-baraja la misma historia: no inventa regímenes que no pasaron.

2. **La correlación se está muriendo mientras esto se escribe.** El motor del
   resultado es corr(caja A, caja B) = 0,075. Esa correlación fue −0,02 hasta
   2019 y +0,12 después; la de BTC contra el S&P pasó de 0,02 a 0,48. Si cripto
   termina de institucionalizarse y correlaciona 0,6 con las acciones, **el
   almuerzo gratis se cierra** y queda un activo volátil más. Nada de lo medido
   acá dice que eso no vaya a pasar; la tendencia de la tabla de la sección 2
   dice que está pasando.

3. **BTC no es un refugio.** Desde 2020, en los peores días del S&P, cae más que
   el S&P. El beneficio no es "protege en la crisis": es "sube por razones
   distintas la mayor parte del tiempo".

4. **El trend no protege de un salto.** Puede sacarte de una caída lenta; no de
   un −70% de la noche a la mañana por regulación, colapso de exchange o falla
   estructural. Con `w=40%` y la caja de cripto invertida al 100%, un −50%
   overnight en BTC cuesta **20% del capital total**, y ningún backtest de
   precios contiene ese evento.

5. **Sesgo de supervivencia del activo.** BTC es el que sobrevivió. Es un sesgo
   mucho menor que el de ALT-05 (36 tokens, cero delistados) porque BTC ya era
   dominante en 2014, pero no es cero.

6. **La mitad del resultado sigue siendo la vieja apuesta.** Sin cripto no hay
   nada: el trend sobre solo-tradicional da 6,35% contra 8,86% del 60/40, y
   `afuera/` ya lo había matado. Este documento no encontró un edge nuevo —
   encontró **la mejor forma de empaquetar el edge que ya se tenía**.

---

## 9. Veredicto

**VIVO, y es lo único que llegó vivo hasta acá en ~1.600 corridas.**

Combinar cripto con tradicional funciona, con tres precisiones que importan más
que el titular:

1. **La hipótesis como estaba escrita es falsa.** El trend multi-activo conjunto
   sobre el universo mezclado NO es el ganador: pierde contra la versión de dos
   cajas separadas y falla uno de los seis cortes. Meter BTC en una canasta
   equiponderada con seis ETFs diluye la única señal que servía.

2. **Lo que gana es no construir nada**: el 60/40 en una cuenta, el bot de
   cripto que ya corre en la otra, 20-40% del capital en la segunda,
   rebalanceando cada mes o cada trimestre. Sharpe 1,42 — **más alto que el de
   cualquiera de las dos partes por separado**, con correlación 0,075 entre
   ellas. Le gana al 60/40 a igual riesgo en los 6 cortes, incluido sin bulls
   (13,01% vs 6,07%) y en 2022-2026 post-bull (9,92% vs 4,06%). Fuera de muestra
   con `w` elegido a ciegas: 19,6% vs 8,73%.

3. **La ventaja no depende de que BTC repita**, y esa es la parte que la
   distingue de "compré un poco de bitcoin". Con BTC rindiendo 0% anual durante
   12 años la mezcla con trend todavía suma +2,15 pp sobre el 60/40 y la versión
   comprada-y-sostenida suma +0,11. Con BTC a −10% anual: +1,87 contra −0,86.

**Mejor número**: mezcla 70/30 → **CAGR 18,0% con vol 12,2%, Sharpe 1,42, MaxDD
−24,2%**, contra 8,9% / 11,1% / 0,82 / −27,3% del 60/40. A igual riesgo: **16,3%
contra 8,9%**.

**Lo que vale en plata**: +7,4 pp de CAGR a igual riesgo. Con $10.000 son $740
al año contra $72 del VPS — **la primera vez en todo el proyecto que la cuenta
da claramente positiva a escala chica** (afuera daba $180 contra $72; el carry
daba negativo). Con $1.000 son $74 contra $72: sigue sin cerrar.

### ¿Vale seguir?

**Sí, pero no construyendo.** Lo accionable no es escribir código: es una
decisión de asignación de capital. El bot ya existe y ya corre; lo que cambia es
qué fracción del patrimonio total se le asigna y qué se hace con el resto. Tres
cosas concretas, en orden:

1. **Nada de esto justifica tocar `src/`.** La caja B es el bot tal como está.
   Si alguna sesión futura propone "un trend multi-activo que opere ETFs y
   cripto junto", este documento dice que eso es **peor** que lo que ya hay.
2. **Vigilar la correlación como métrica de primera clase.** Es el único
   supuesto del que depende todo el resultado, y viene subiendo. Una corr
   rodante de 1 año entre la caja A y la caja B sostenida por encima de ~0,4
   invalida la tesis y hay que decirlo antes, no después.
3. **El `w` no se optimiza.** El walk-forward lo empuja a 95% porque está
   mirando un bull. La meseta 20-40% es ancha y elegir dentro de ella por
   tolerancia al riesgo —no por backtest— es la decisión honesta.

---

## Archivos

| | |
|---|---|
| `motor.py` | motor con costo por activo + `test_paridad_local()` contra `lab.simular` |
| `corr.py` | bloque 1: correlaciones por período, mensuales, en pánico, rodantes |
| `mezclar.py` | bloque 2: grid de mecánicas × universos, tablas a igual riesgo, mitades |
| `ataques.py` | bloque 3: % óptimo, rebalanceo, sin bulls, sub-períodos, anual, lastre, ruina, costos |
| `ataques2.py` | bloque 4: contra la caja simple, walk-forward, vecindad |
| `ataques3.py` | bloque 5: costo entre cajas, WF del reparto, escenarios |
| `verificar.py` | bloque 6: grid abierto, **detección del bug de calendario**, ventanas independientes |
| `correccion.py` | bloque 7: **todo re-corrido con la caja de cripto correcta** |
| `ataque_final.py` | bloque 8: bootstrap de trayectoria, varas pasivas, operabilidad |
| `resumen.py` | bloque 9: la tabla maestra |
| `RESUMEN_maestro.csv` | la tabla de la sección 3 |
| `corr_*.csv`, `ataque_*.csv`, `cierre_*.csv`, `verif_*.csv`, `final_*.csv` | resultados crudos |

Reproducir en orden: `corr` → `mezclar` → `ataques` → `ataques2` → `ataques3` →
`verificar` → `correccion` → `ataque_final` → `resumen`.
