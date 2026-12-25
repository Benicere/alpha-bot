# Patio de recreo — qué salió de dar rienda suelta (06-07/08/2026)

Exploración sin restricciones de método, capital ni mercado. 84 combinaciones
de 9 mecánicas distintas sobre 6 años de datos, más un interrogatorio de 7
frentes a la que sobrevivió.

## Lo que se probó

Trend following (media móvil, ensemble de horizontes, breakout Donchian),
momentum transversal, reversión de corto plazo, funding como señal de selección,
trend filtrado por funding, pairs trading BTC/ETH, y todo lo anterior con y sin
**vol targeting** (escalar la exposición según la volatilidad del mercado).

Dos universos: **limpio** (BTC+ETH, cero sesgo de supervivencia porque no se van
a delistar nunca) y **amplio** (36 pares, con el asterisco de ALT-05).

## Lo que sobrevivió

**Trend following con vol targeting sobre BTC+ETH.** La regla completa:

> Si el precio está por encima de su media móvil de 200 días, estar comprado.
> Si está por debajo, ir a efectivo. La cantidad que se compra se ajusta para
> que el riesgo del portafolio apunte a un 30% anual: cuando el mercado se pone
> violento, se achica la posición; cuando se calma, vuelve al 100%.

Es la estrategia más vieja y aburrida que existe. No predice nada.

> **Los números de abajo se mueven con los datos, y eso es normal.** Se
> calcularon con velas **hasta el 2026-06-10** (que es lo que había en la base
> cuando se corrió la exploración). Al 2026-08-07, con dos meses más de datos
> —que fueron malos—, la misma configuración da **CAGR 31,1% | Sharpe 1,18 |
> MaxDD -25,4% | Calmar 1,22**. Si corrés `verificar_ganadora.py` hoy vas a ver
> el número nuevo, no el de esta tabla: no es un error, es que el backtest
> incluye más historia. Por eso lo que se promete es un **rango** (15-25%
> anual), no una cifra exacta.

| Métrica (datos hasta 2026-06-10) | Valor |
|---|---|
| CAGR (backtest completo) | **32,0%** |
| Retorno mensual equivalente | **2,34%** |
| Sharpe | 1,19 |
| Peor caída | **-25,4%** |
| Calmar (retorno / peor caída) | 1,26 |
| Años sin pérdida seria | **6 de 6** (peor: -3,9%) |
| Probabilidad de perder la mitad del capital | **0,0%** |

### Lo que hace bien: no gana más, pierde muchísimo menos

| Año | Estrategia | Comprar y esperar |
|---|---|---|
| 2021 | +60,5% | +198,2% |
| 2022 | **-3,9%** | **-65,2%** |
| 2023 | +46,4% | +122,7% |
| 2024 | +58,3% | +82,8% |
| 2025 | +5,3% | -6,4% |
| 2026 | +0,0% | **-37,7%** |

Comprar y esperar da 39,6% anual con una caída de **-76%**. La estrategia da 32%
con **-25%**. Prácticamente el mismo retorno con **un tercio del pozo**. En los
tres años en que el mercado cayó, la estrategia terminó plana en vez de perder
entre 6% y 65%. Ahí está todo el valor: no en ganar más, en no perder.

### Y esta es la diferencia con todo lo anterior: ESCALA

| Capital | CAGR | vs $10k |
|---|---|---|
| $1.000 | 32,0% | 100% |
| $10.000 | 32,0% | 100% |
| $100.000 | 32,0% | 100% |
| $1.000.000 | 31,6% | 99% |
| **$10.000.000** | **28,0%** | **88%** |

El momentum de ALT-05 moría a los $100.000. Este aguanta **diez millones**
porque opera solo BTC y ETH (la liquidez más profunda que existe en cripto) y
rebalancea poco. Es exactamente lo contrario del problema anterior.

## El interrogatorio: dónde se le buscó la falla

1. **Vecindad del parámetro** — es una **meseta, no un pico**. 22 de 50
   combinaciones de lookback (50-300 días) × vol target (20-40%) dan CAGR > 20%
   con caída ≤ 35%. Mediana de toda la familia: 27,4%. No depende de acertar el
   número exacto. (`vecindad.csv`)
2. **Costos** — a costos **x5** todavía rinde 27,9%. No vive de fees finos.
3. **Bootstrap 5.000 años sintéticos** — peor caída P90: -28%; probabilidad de
   año negativo 17%; **de perder la mitad: 0,0%**.
4. **Por activo** — funciona en BTC solo (22,5%) y en ETH solo (27,0%); juntos
   mejora (32%). No depende de un activo.
5. **Más activos lo EMPEORAN** — con 8 grandes: Calmar 0,63; con 36 pares: 0,60;
   con BTC+ETH: **1,22**. (`universos.csv`) Acá menos es más, y de paso el universo bueno es
   justo el que no tiene sesgo de supervivencia.
6. **Ejecución tardía** — si la orden llega **1 día tarde**, el Calmar cae de
   1,26 a 0,95; con 2 días, a 0,72. Es sensible: hay que ejecutar en el día.
7. **Walk-forward** — acá está el asterisco importante: eligiendo el parámetro
   solo con el pasado y midiendo en el futuro, el compuesto de todas las
   ventanas fuera de muestra da **+9,7% anual**, no 32%. 6 de 11 ventanas
   positivas. (`walkforward_ganadora.csv`)

## El número honesto

**Entre 10% y 32% anual, y la verdad está más cerca del medio.**

- 31-32% es el backtest completo con el parámetro elegido sabiendo el resultado.
- 9,7% es el piso pesimista: reoptimizar cada 6 meses agrega ruido, y un trend
  follower de verdad **no reoptimiza** — fija la media de 200 días (el estándar
  de la industria desde hace 40 años) y no la toca nunca.
- 27,4% es la mediana de la familia entera, que es lo que esperarías si elegís
  un parámetro razonable a ciegas.

**Expectativa razonable: 15-25% anual, o sea 1,2-1,9% mensual**, con la certeza
de que va a haber años planos y caídas del 25-30%.

## Cuándo NO funciona (leer antes de entusiasmarse)

- **En mercados laterales largos da cero.** 2026 terminó en +0,0%: protegió
  perfectamente, no generó nada. Si cripto entra en una década muerta, esto
  devuelve el capital intacto y nada más. No es una máquina de plata: es un
  paracaídas con motorcito.
- **El período medido (2020-2026) fue mayormente alcista.** Un seguidor de
  tendencia long-only en activos que se multiplicaron por 8 tiene viento a
  favor. Los años bajistas que contiene (2022, 2026) muestran que protege, pero
  no hay en la muestra una década perdida como la que vivió el oro entre 1980 y
  2000.
- **58% del tiempo está en efectivo sin rendir nada.** Poner ese efectivo en un
  earn sumaría ~2 puntos anuales; no está contado (es conservador).
- **Hay que ejecutar el mismo día.** Un día de demora se come un cuarto del
  Calmar. Esto necesita un bot corriendo, no revisar el celular cuando te
  acordás.
- **CORRECCIÓN (07/08): no opera "unas pocas veces por año".** Esa afirmación
  inicial era falsa y se verificó midiendo el turnover real: **rota 11,2 veces
  el capital por año**. Los cambios de señal (entrar/salir del mercado) sí son
  pocos —13,7 por año por activo— pero el vol targeting mueve plata casi todos
  los días: en el 22% de las jornadas ajusta más del 1% del capital. Los costos
  ya están contados en todos los números de arriba (y aguanta x5), pero cambia
  el requisito de infraestructura: **necesita un bot confiable operando a diario**,
  no una revisión ocasional.
- **La tentación de "mejorarlo" a mitad de camino** es el mayor riesgo real de
  esta estrategia, y no está en ninguna tabla.

## La combinación, para quien quiera dormir tranquilo

| Mezcla | CAGR | Mensual | Peor caída | Calmar |
|---|---|---|---|---|
| 100% carry | 8,0% | 0,64% | 0,0% | — |
| **25% trend / 75% carry** | **12,6%** | **0,99%** | **-7,1%** | **1,78** |
| 50% / 50% | 16,7% | 1,30% | -17,0% | 0,98 |
| 100% trend | 23,4% | 1,77% | -35,9% | 0,65 |

El mejor Calmar de todo lo probado en 14 meses de proyecto es la mezcla
**25% trend / 75% carry**: 12,6% anual con una caída máxima de 7%. Menos
retorno, pero un perfil que una persona real puede sostener sin abandonarlo en
el peor momento — que es la forma más común en que estas estrategias fracasan.

## Qué se requiere para operarlo

1. **Capital**: funciona desde $1.000 hasta $10.000.000. Abajo de $5.000 el VPS
   se come una parte notable.
2. **Infraestructura**: mucho menos de la que ya está construida. Velas diarias
   de BTC y ETH, una media móvil, una medida de volatilidad, y órdenes de
   mercado. **El collector, la base, el executor y el monitoreo ya existen.**
3. **Mercado**: no necesita perpetuos ni funding ni apalancamiento. Se puede
   hacer con **spot** — lo que elimina el riesgo de liquidación por completo.
4. **Lo que NO se necesita**: predicción, machine learning, datos alternativos,
   baja latencia, ni fees institucionales.

## Realidad operativa (verificado 07/08/2026, antes de decidir implementarlo)

**Arrancando en cualquier día de los 6 años y aguantando 1 año** (1.674 fechas
de inicio posibles): peor caso -18,3%, P10 -5,6%, mediana +18,4%, mejor +144%.
**Probabilidad de terminar el año en negativo: 16%.** No depende de acertar el
momento de entrada.

**Arrancando en cualquier día y mirando a los 2 meses**: peor -21,0%, mediana
+1,7%, **29% de probabilidad de estar en negativo**. Dos meses no dicen nada
sobre esta estrategia.

**Por qué 2 meses de paper no la validan**: en ventanas de 60 días, el **51% no
tiene ni un cambio de señal**. La estrategia vive en escala de meses y años.
Un paper de 2 meses valida la **plomería** (que el bot ejecute, no se caiga, las
órdenes salgan) — no la estrategia, que ya está validada con 6 años de datos.

**Estado del mercado al 07/08/2026**: BTC y ETH están **por debajo** de su media
de 200 días. La señal está en **cero**: hoy la estrategia estaría en efectivo.
Los últimos 12 meses la estrategia hizo **-15,5%** mientras comprar y esperar
hizo **-55,6%**: protegió tres cuartas partes de la caída, pero perdió. Estuvo
con posición abierta solo el 28% del tiempo.

## Archivos

`resultados_todos.csv` (84 corridas), `vecindad.csv` (50 combinaciones),
`walkforward_ganadora.csv`, `curva_ganadora.csv`, `universos.csv`.
Código: `lab.py` (motor), `estrategias.py` (señales), `correr_todo.py`,
`verificar_ganadora.py`, `extensiones.py`.

El motor hereda los 18 tests de sanidad de ALT-05 (no look-ahead verificado,
costos vs turnover, drift de pesos). El vol targeting usa volatilidad realizada
desplazada una barra: nunca mira el día que está por operar.

## Addendum 02/11/2026 — el costo era el de futuros

Todos los números de este expediente cobran **0,07% por lado**: el fee taker de
FUTUROS (0,05%) más 0,02% de deslizamiento. La estrategia opera SPOT, donde el
fee es 0,10%: el costo real es **0,12% por lado**. `lab.py` se deja como está,
porque es la referencia congelada de lo que se validó.

Con el costo real, el replay sobre la misma historia (2020-03 → 2026-10) da
**CAGR 32,7% en vez de 33,3%** y peor caída 24,2% en vez de 23,9%: **0,7 puntos
menos por año**, con 10,2 veces el capital operado por año. El veredicto no
cambia: a costos x5 (0,35% por lado) ya rendía 27,9%.
