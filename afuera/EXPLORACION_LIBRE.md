# AFUERA — exploración libre, sin filtros (07/09/2026)

> Segunda pasada. La primera (ver `REGISTRO.md`) probó 3 mecánicas long-only
> sobre 6 activos y se autolimitó con el marco de las cuatro fuentes de
> rendimiento. El autor señaló que se veía tímida y tenía razón: ese marco sirve
> para **descartar con argumento después**, no para decidir qué mirar. Usarlo
> como filtro de entrada es descartar por teoría en vez de por datos —
> exactamente lo contrario de lo que hizo el patio de recreo.
>
> Acá se probó todo lo que había quedado afuera.

## Alcance

**~1.600 corridas** | 9 universos | ~15 mecánicas | hasta 27,7 años de historia.

| | |
|---|---|
| Universos | clases de activo, clases ampliadas (12), sectores (9), índices US, global, bonos, materias primas, monedas, y uno de 22 activos |
| Mecánicas nuevas | reversión (2 variantes), long-short, breakout, mínima varianza, ensembles de señal, filtro de volatilidad (VIX en ambas direcciones), estacionalidad de fin de mes, carry de curva de bonos, apalancamiento |
| Ya probadas antes | trend absoluto, momentum transversal, paridad de riesgo |

## Resultados

### 1. La reversión existe pero no es robusta

Fue el hallazgo que la primera pasada se perdió entera: comprar lo que más cayó
dio los **CAGR más altos de toda la exploración** (15,3%), y en sectores aguanta
27,7 años.

Al mirarla de cerca: **11 de 252 configuraciones** con Sharpe ≥0,60, y todas con
ventana de **2 días**. Un pico aislado en `lb=2` no es una propiedad del
mercado — es ruido de microestructura que además exigiría ejecución perfecta.
Los drawdowns van de -33% a -52%. **Muerta.**

### 2. Trend y reversión NO se complementan

La hipótesis era buena: son opuestos por construcción (uno compra lo que sube,
el otro lo que se cayó), así que sus retornos deberían estar poco
correlacionados y la mezcla debería mejorar el Sharpe. Es diversificación de
SEÑAL, que el proyecto nunca había probado.

Correlación medida entre sus retornos: **+0,26** (clases), **+0,31** (clases+),
**+0,60** (sectores). Positivas. No diversifican, y la mezcla empeora el Sharpe
(0,77 contra 0,83 del ensemble sin reversión). **La idea era razonable y los
datos dijeron que no.**

### 3. Apalancar recorre la frontera; no la mueve

| risk parity | CAGR | Sharpe | MaxDD |
|---|---|---|---|
| 1,0× | 5,9% | **0,84** | -18,3% |
| 1,5× | 7,7% | 0,75 | -27,2% |
| 2,0× | 9,4% | 0,70 | -35,3% |
| 3,0× | 12,4% | **0,65** | -49,3% |

El Sharpe **cae monótonamente**. Apalancar compra retorno al precio exacto del
riesgo, más el costo de financiar (se cobró 2% anual sobre la parte prestada —
ignorarlo haría ver al apalancamiento como gratis, que es el error que arruina
este análisis). No crea valor: mueve el punto a lo largo de la misma recta.

### 4. El resultado que cierra todo: a igual riesgo, nadie le gana al 60/40

Esta es la comparación que faltaba en las dos rondas anteriores. Un Sharpe
superior con CAGR bajo **no es una ventaja**: es tomar menos riesgo, algo que
cualquiera consigue dejando parte del capital en efectivo. La comparación
honesta es llevar todo al mismo nivel de volatilidad (11,3%, la del 60/40):

| Estrategia | Factor | CAGR | Sharpe | MaxDD |
|---|---|---|---|---|
| **VARA 60/40** | 1,00 | **8,7%** | 0,80 | -30,0% |
| ens trend+mom+rp | 1,26 | 8,5% | 0,79 | -26,0% |
| riskparity | 1,57 | 8,0% | 0,74 | -28,4% |
| trend200 | 1,08 | 7,1% | 0,66 | -32,4% |
| momXS 6m k2 | 0,83 | 8,9% | 0,81 | **-19,9%** |

Y mitad por mitad, que es donde murió el candidato de la ronda 1:

| CAGR a igual riesgo | mitad 1 | mitad 2 |
|---|---|---|
| **VARA 60/40** | **8,27%** | **9,10%** |
| ens trend+mom+rp | 7,79% | 8,93% |
| momXS 6m k2 | 7,21% | 11,34% |
| riskparity | 7,69% | 7,55% |
| trend200 | 6,23% | 7,10% |

**Ninguna le gana al 60/40 a igual riesgo en ambas mitades. Ninguna.**

## Veredicto

**No hay nada.** Después de ~1.600 corridas sobre 9 universos y 15 mecánicas,
con hasta 27,7 años de historia, el mejor resultado disponible para un retail
sistemático afuera de cripto es **60% acciones, 40% bonos, rebalanceado** — que
no necesita bot, ni VPS, ni datos, ni decisiones, ni que nadie mire una pantalla.

El techo de Sharpe de toda la exploración fue **0,90**, y perteneció a una
estrategia con 5,1% de CAGR.

## Lo único que sí se puede comprar

**Menos drawdown a igual retorno.** `momXS 6m k2` a igual riesgo da -19,9% de
caída máxima contra -30,0% del 60/40, con CAGR equivalente (8,9% vs 8,7%). Es
real y es medible.

Pero es **otro producto** del que se estaba buscando: no es ganar más, es
aguantar mejor. Y cuesta un bot, un VPS, mantenimiento y la disciplina de
seguirlo durante 20 años. Si el objetivo es "no vender en el peor momento",
sale más barato comprar el 60/40 y no mirar la cuenta.

## Lo que esta ronda enseñó sobre el método

**Un error propio, la quinta aparición del mismo patrón.** El bloque de
apalancamiento de la ronda 2 decía medir "¿apalancar mueve la frontera?" y no lo
medía: a cada versión apalancada le pasaba `vol_target=0.10`, y el vol targeting
escala hacia abajo para alcanzar su objetivo — **deshacía el apalancamiento que
el test acababa de aplicar**. Por eso el CAGR se estancaba en ~8,5% con 1,5×, 2×
y 3× por igual. No era una frontera: era el escalado cancelando el experimento.

Es el mismo patrón que el SL del min_hold, el funding predicho, los SHORTs
fantasma y el universo del carry: *la herramienta mide algo distinto de lo que
dice medir*. Lo escribí yo, en la misma sesión en que lo nombré cuatro veces
como la lección más cara del proyecto. Se detectó porque el resultado era
sospechosamente plano, y se corrigió en `ronda3.py`.

**La moraleja no es "tener más cuidado"** — eso ya se intentó cuatro veces. Es
que cualquier resultado con forma de meseta perfecta merece que se revise si el
experimento se está midiendo a sí mismo.

## Archivos

| | |
|---|---|
| `mecanicas.py` | las 15 mecánicas |
| `explorar.py` | la corrida amplia (1.328 filas → `exploracion.csv`) |
| `ronda2.py` | reversión a fondo, combinaciones, estabilidad |
| `ronda3.py` | apalancamiento medido bien, comparación a igual riesgo |
| `lab.py` + `test_paridad.py` | motor, con paridad probada contra `patio_de_recreo` |
