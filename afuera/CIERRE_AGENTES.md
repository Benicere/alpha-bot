# AFUERA — cierre de los cinco frentes (09/09/2026)

Cinco investigaciones en paralelo, una por familia que el proyecto nunca había
tocado. Cada una con datos propios, ataques propios y el mismo estándar: **a
igual riesgo contra la vara, en todos los sub-períodos.**

**Resultado: 4 muertos, 1 vivo.**

| Frente | Veredicto | Causa |
|---|---|---|
| Volatilidad (VRP) | MUERTO | la anomalía existe; el vehículo se la come entera |
| Acciones individuales | MUERTO | la ventaja era sesgo de supervivencia (+4,19 pp) |
| Pares / arbitraje estadístico | MUERTO | decae década a década hasta ser negativo |
| Macro / curva de tasas | MUERTO | la ventaja venía de las tasas altas, no de la señal |
| **Cripto + tradicional** | **VIVO** | correlación 0,075 entre dos cajas que ya existen |

Nota operativa: tres de los cinco agentes fueron cortados por el límite de la
API antes de escribir su síntesis, pero **dejaron todos los datos, scripts y
salidas en disco**. Los veredictos de abajo se leyeron de esos CSV.

---

## 1. Volatilidad — la primera anomalía que se confirma y muere igual

**La prima de riesgo de volatilidad EXISTE.** Medida sobre 33 años: **+3,67
puntos** entre implícita y realizada, 83,3% de días positivos, y estable fuera
de muestra (1990-2010: +3,71 / 2011-2026: +3,62).

Es la primera vez en el proyecto que una anomalía se confirma empíricamente. Las
anteriores murieron porque la señal no estaba. **Ésta está, es grande, y el
vehículo para cobrarla se come más de lo que paga. No es una ineficiencia: es
un precio justo.**

El mejor número fue el CAGR más alto de toda la exploración —**31,1%**— con
25,5% de probabilidad de perder la mitad del capital. A igual riesgo contra el
60/40: **7,66% vs 10,00%**. Para igualar el riesgo hay que tener el 17,5% de la
posición.

**Los dos hallazgos de datos que valen aparte:**

1. **El filtro que "esquivaba" los cracks lo hacía por casualidad.** Evitó
   febrero 2018 por **un día** (el ratio cerró en 1,016) y agosto 2024 por **dos
   milésimas** (1,002). Con 0,999 se comía un −43%. No es gestión de riesgo: es
   un cara o cruz que salió bien dos veces.
2. **SVXY no es un instrumento, son dos pegados**: beta −1,000 hasta feb-2018,
   **−0,501** desde abr-2018 (ProShares le cambió el mandato tras el crack).
   Cualquier backtest sobre "SVXY 2011-2026" mide una quimera.

Detalle con ironía: el único año con prima negativa en tres décadas es **2008**,
justo el que la muestra negociable no puede contener porque esos ETFs no existían.

---

## 2. Acciones individuales — la ventaja era saber quién no quebró

56 años de datos (1970-2026), 28 acciones del Dow, factores clásicos: momentum
12-1, reversión, baja volatilidad, long-short.

**El sesgo de supervivencia, cuantificado:**

| Referencia | Sobrevivientes | Índice real | Brecha |
|---|---|---|---|
| S&P 500 con dividendos (46,7 años) | 15,71% | 11,51% | **+4,19 pp** |
| S&P 500 solo precio (56,7 años) | 14,60% | 8,11% | **+6,49 pp** |

Simplemente **tener** las 28 que sobrevivieron hasta 2026 regala 4,2 puntos
anuales sobre el índice. Eso no es estrategia: es información del futuro.

**El ataque definitivo** — contra RSP (S&P 500 equiponderado real, la única vara
sin sesgo), 2003-2026, a igual riesgo:

| | CAGR | Sharpe exceso |
|---|---|---|
| rev 3m k20 (la mejor) | 13,33% | 0,65 |
| **hold de los 28 sobrevivientes** | **12,52%** | 0,61 |
| **VARA RSP (sin sesgo)** | **11,34%** | 0,56 |
| mom 12-1 k10 | 10,30% | 0,51 |
| LS mom 12-1 k10 | **−5,33%** | −0,26 |

De los ~2 puntos sobre RSP, **1,2 vienen del sesgo**. Queda menos de 1 punto de
estrategia real, con **turnover del 850% anual**. Varias configuraciones pierden
contra no hacer nada, y el long-short es una catástrofe (−5,33%, MaxDD −87%).

Dato lateral: `lowvol w63 k30` sobre 28 acciones tiene a JNJ, KO, PG, XOM y MMM
al **100% del tiempo**. Con k=30 sobre un universo de 28 no hay selección: es
hold con pasos extra.

---

## 3. Pares / arbitraje estadístico — el fósil de una ineficiencia

Pares elegidos por lógica económica (GLD/SLV, XOM/CVX, KO/PG, TLT/IEF,
EWA/EWC...), z-score rodante, sin look-ahead.

**El decaimiento, década por década:**

| Década | CAGR | Sharpe | Exceso sobre letras del Tesoro |
|---|---|---|---|
| 1981-1989 | 5,77% | **1,54** | −3,13 pp |
| 1990-1999 | 3,64% | 1,32 | −1,33 pp |
| 2000-2009 | 1,77% | 0,75 | −0,95 pp |
| 2010-2019 | **−0,07%** | −0,04 | −0,62 pp |
| 2020-2026 | **−0,44%** | −0,23 | −3,31 pp |

**El Sharpe cae monótonamente de 1,54 a −0,23 a lo largo de 45 años.** La
mecánica funcionaba de verdad en los 80 y se fue extinguiendo hasta ser
negativa. Es la misma historia que el funding en cripto (600→50 trades), pero
en cámara lenta a lo largo de cuatro décadas — y con la columna que remata:
**ni siquiera le ganó a la tasa libre de riesgo en ninguna década.**

A igual riesgo contra el 60/40: **1,84% vs 9,00%**, y para llegar ahí hay que
apalancar 6,5×, que un retail no puede. Mitad 1 +0,49%, mitad 2 **−0,28%**.

---

## 4. Macro / curva de tasas — la ventaja no era la señal, era el efectivo

La pendiente de la curva (10 años menos 3 meses) como interruptor: curva normal
→ 60/40, curva invertida → efectivo. 56 años.

El test de permutación daba **p = 0,002** con 25 episodios y +1,63 pp de
ventaja. Parecía real. Hasta abrir el aporte por década:

| Década | % del tiempo en efectivo | Tasa a 3 meses | Aporte de la señal |
|---|---|---|---|
| 1970 | 30,2% | 6,29% | **+4,27 pp** |
| 1980 | 19,8% | 8,82% | +1,68 pp |
| 1990 | 7,2% | 4,85% | +0,56 pp |
| 2000 | 25,0% | 2,68% | +1,36 pp |
| 2010 | 10,0% | **0,55%** | **−1,83 pp** |
| 2020 | 54,8% | 2,82% | **−1,62 pp** |

**Toda la ventaja histórica venía de que el efectivo rendía 6-9%.** Cuando la
señal dice "andate a efectivo", lo que la estrategia cobra es la tasa corta. En
los 70 eso pagaba 8,5% anual; en la década de 2010 pagaba 0,55% y la señal
**destruyó** 1,83 puntos por año.

Las dos últimas décadas son negativas. El p-valor de 0,002 es real y es
irrelevante: mide que la señal hizo algo, no que ese algo siga pagando. Un
backtest de 56 años que promedia tasas del 8% con tasas del 0% no describe
ningún mundo en el que se pueda operar.

---

## 5. Cripto + tradicional — el único vivo

**La hipótesis que se le dio al agente era falsa** y eso importa: meter BTC en
una canasta equiponderada con seis ETFs no funciona (le da 13% del capital y
diluye la única señal que servía). Lo que funciona es **no construir nada**.

Dos cajas separadas: el 60/40 en una, el bot de trend de cripto que ya corre en
la otra, 70/30 entre ellas, rebalanceando trimestral.

| | CAGR | Vol | Sharpe | MaxDD |
|---|---|---|---|---|
| 60/40 solo | 8,9% | 11,1% | 0,82 | −27,3% |
| Trend cripto solo (el del VPS) | 36,7% | 28,4% | 1,24 | −39,4% |
| **Mezcla 70/30** | **18,0%** | 12,2% | **1,42** | **−24,2%** |

**El Sharpe de la mezcla supera al de las dos partes por separado.** Eso no es
data mining: es la firma matemática de combinar cosas descorrelacionadas.
Correlación entre las cajas: **0,075**.

A igual riesgo: **16,3% vs 8,9%**. Gana en **6 de 6 cortes**, incluido sin los
bulls (13,0% vs 6,1%) y en 2022-2026 post-bull (9,9% vs 4,1%). Walk-forward con
el reparto elegido a ciegas: gana 7 de 8 ventanas. P(perder la mitad) = 0%.

**El ataque que decide — ¿y si BTC no repite?** (ventaja en pp sobre el 60/40, a
igual riesgo):

| Escenario | Mezcla 70/30 | Comprar 10% de BTC |
|---|---|---|
| BTC rinde como el S&P | +4,45 | +1,33 |
| BTC rinde **0%/año durante 12 años** | **+2,15** | +0,11 |
| BTC rinde **−10%/año** | **+1,87** | **−0,86** |

Ahí está la diferencia con "compré un poco de bitcoin": **el trend se sale y el
capital vuelve al 60/40.** La ventaja sobrevive aunque cripto no dé nada nunca
más. Bootstrap sobre 300 trayectorias sintéticas de BTC: P(ventaja > 0) = 97%.

### Las tres advertencias que NO hay que perder de vista

1. **La correlación se está muriendo mientras esto se escribe.** BTC vs S&P:
   0,02 (2014-17) → **0,45** (2022-23), rodante hoy en 0,48. Todo el resultado
   depende de corr(cajas) = 0,075. Es el supuesto a vigilar, no una constante.
2. **BTC no es refugio.** En el peor 5% de días del S&P desde 2020 cae **más**
   que el S&P (−5,2% vs −2,8%). Diversifica en promedio, no en el momento en que
   más se lo necesita.
3. **Son 11,9 años y tres ventanas independientes.** Ganó 3 de 3, pero son tres
   números. El 60/40 tiene un siglo; BTC tiene doce años, todos dentro del mayor
   bull de un activo nuevo.

### Sobre el capital

Con **$10.000**: +$740/año contra $72 de VPS. **Es la primera vez en todo el
proyecto que la cuenta cierra claramente.** Con $1.000 sigue sin cerrar.

Además baja el tiempo para separar señal de suerte de **4,7 a 3,3 años**, que
era el cuello de botella declarado del bot.

---

## El patrón, otra vez

**Sexta aparición de "la herramienta mide otra cosa"**, encontrada por el propio
agente: la media de 200 se calcula sobre *filas*. Al alinear cripto (que cotiza
7 días) con ETFs (5 días), 200 filas = **280 días de calendario**. La caja de
cripto de su backtest no era la estrategia del VPS (28,2% vs 12,3% en la misma
ventana). Lo detectó, lo corrigió, y todos los números publicados son
post-corrección.

Van seis apariciones del mismo patrón en un solo proyecto: el SL del min_hold,
el funding predicho, los SHORTs fantasma, el universo del carry, el vol
targeting que cancelaba el apalancamiento, y ahora la MA sobre filas vs
calendario. **Ninguna fue un bug escrito: las seis fueron una suposición que
nadie verificó.**

---

## Qué es esto y qué no

El resultado del frente 5 es un **candidato fuerte, no un hallazgo validado**.
Le falta lo mismo que a todo lo demás: un pre-registro firmado antes de
mirarlo, con criterios que no se renegocien.

Pero tiene dos propiedades que ninguno de los ~1.600 anteriores tuvo:

1. **No requiere construir nada.** El bot ya es la caja B; el 60/40 se compra en
   dos clicks. Es una decisión de asignación de capital, no de código.
2. **Sobrevive al escenario en que su activo estrella no rinde nunca más.**

Archivos: `afuera/agentes/{volatilidad,cripto_mas_trad,acciones,pares,macro}/`
