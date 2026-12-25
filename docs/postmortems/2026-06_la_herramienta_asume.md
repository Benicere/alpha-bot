# Seis veces el mismo error — "la herramienta asume ≠ el bot hace"

**Severidad**: la más alta del proyecto · **Detectado por**: seis formas distintas
**Fuente**: `ARCHITECTURE.md` > Mandamiento 13 (tabla canónica), `CLAUDE.md`
(auditoría del 10/06/2026), `reports/sweep_summary.md`

---

## Qué pasó

Seis veces, entre abril y septiembre de 2026, **una herramienta de análisis midió
algo distinto de lo que decía medir**. No fueron seis bugs distintos: fue el mismo
error seis veces, con seis disfraces.

Ninguna de las seis fue un error de tipeo. Las seis fueron **una suposición que
nadie verificó**.

| # | Qué asumía la herramienta | Qué hacía el sistema real |
|---|---|---|
| 1 | El backtest desactivaba el stop loss durante el `min_hold` | El bot vivo lo ejecuta **siempre** |
| 2 | El collector guardaba el funding "del período" | Guardaba la **predicción**, no la tasa liquidada |
| 3 | El Monte Carlo sampleaba de un pool con SHORTs | La estrategia era **long-only** |
| 4 | El carry operaba el universo validado (36 pares) | Operaba la whitelist heredada (**8 pares**) |
| 5 | El test medía el efecto de apalancar | El vol targeting **lo cancelaba** |
| 6 | La MA de 200 eran 200 días | Eran **280 de calendario** al mezclar mercados |

*El #2 tiene su propio expediente en
[2026-04_funding_predicho.md](2026-04_funding_predicho.md); acá cuenta como
aparición del patrón, no se repite.*

## Cuándo

| | |
|---|---|
| Primera aparición | ~abril 2026 (#1 y #2, descubiertos el 10/06) |
| Última aparición | septiembre 2026 (#6) |
| **Se repitió** | **seis veces en ~5 meses** |
| La regla se escribió | 09/09/2026, después de la sexta |

## Cómo se detectó — **las seis, de formas distintas**

Este es el campo que más enseña del expediente, porque **no hay un método
común**. Cada una se cazó de una manera:

| # | Cómo apareció |
|---|---|
| 1 | Auditoría integral que leyó el código del backtest línea por línea. El `continue` estaba **antes** del chequeo de SL |
| 2 | Comparando la base contra la API oficial de Binance |
| 3 | La misma auditoría, revisando qué pool alimentaba el Monte Carlo |
| 4 | **Viendo el resultado en cero.** 54 días de carry que dieron +$0,03 obligaron a preguntar por qué |
| 5 | **Sospecha metodológica**: el resultado era demasiado prolijo. El CAGR se quedaba clavado en ~8,5% para 1,5×, 2× y 3× de apalancamiento |
| 6 | Revisando la definición de la ventana al mezclar mercados con calendarios distintos |

**Ninguna la encontró un test.** Las seis salieron de que un humano mirara un
resultado que olía raro.

La #5 merece mención aparte: es la única que **no se detectó comparando contra
algo**, sino desconfiando de la forma del resultado. Que tres niveles de
apalancamiento distintos dieran casi el mismo número no es imposible — es
sospechosamente limpio. De ahí salió el corolario del Mandamiento 13:

> Un resultado con forma de meseta perfecta o de coincidencia demasiado limpia
> merece que se revise si el experimento se está midiendo a sí mismo.

## Cuánto costó

**El #1 invalidó los números de referencia del proyecto entero.** El `PF ≈ 1,75`
que justificaba la configuración en producción resultó ser **artefacto**: con el
stop loss honesto, la misma config daba **PF 0,85** — o sea, perdía.

Ese número había sido citado en cinco documentos durante meses.

**El #4 costó un experimento completo.** El carry corrió **54 días sin
intervención** y dio +$0,03. La conclusión natural habría sido "el carry no
sirve", y habría sido falsa: estaba operando 8 pares cuando se había validado con
36. La simulación con el universo correcto daba **7,95% de mediana** contra 4,92%
del mutilado.

> **El experimento no midió la estrategia: midió una versión mutilada de la
> estrategia.** Y nadie se habría enterado si el resultado hubiera sido apenas
> bueno en vez de cero.

**El #3** contaminó la tabla que decidió el sizing 3×30%.
**El #5** hizo concluir que el apalancamiento "no servía", cuando lo que pasaba es
que el test se anulaba a sí mismo.

## Por qué fue posible — **y por qué seis veces**

Acá está la pregunta que ningún caso suelto contesta.

La condición de fondo es la misma en las seis: **el proyecto tenía dos
implementaciones de la misma lógica** —una en la herramienta de análisis, otra en
el bot vivo— y **nada las ataba**. Se escribían por separado, se modificaban por
separado, y la única forma de saber si coincidían era que alguien las leyera en
paralelo.

Cada divergencia individual es invisible por diseño: las dos piezas funcionan, las
dos dan números plausibles, y ninguna falla.

**Por qué se repitió seis veces pese a prometer más cuidado:**

Después de la #1 y la #2 se prometió tener más cuidado. Apareció la #3.
Después de la #3 se prometió revisar mejor. Apareció la #4.
Después de la #4 se prometió verificar el universo. Aparecieron la #5 y la #6.

> **"Tener más cuidado" falló cuatro veces seguidas, y no por falta de voluntad.**
> Falló porque no es un mecanismo: depende de que alguien se acuerde, en el
> momento correcto, de una cosa entre muchas. Eso funciona hasta que no.

Ese es el hallazgo del grupo, y no se ve mirando ningún caso por separado: **la
intención no escala, el mecanismo sí.**

## Qué lo arregló

Cada aparición tuvo su arreglo puntual (el `continue` movido, el pool filtrado, el
universo corregido, la ventana redefinida). Pero el arreglo de la **causa** llegó
recién con la sexta:

**El Mandamiento 13**, escrito el 09/09/2026 en `ARCHITECTURE.md`:

> Si escribís una herramienta que simula, backtestea, replica o reimplementa algo
> que ya existe validado, **el mismo commit trae un test que corre las dos y exige
> resultados idénticos.**

## Qué lo previene

Dos mecanismos vivos, **verificados el 11/09/2026**:

| Mecanismo | Qué ata | Estado |
|---|---|---|
| `tools/analysis/trend_replay.py` | El core real del bot contra el backtest que lo validó, día por día sobre 6 años | ✅ **2378/2378** en BTC y ETH |
| `tests/test_simlab_paridad.py` | Las cuatro copias del motor de simulación a la fuente única | ✅ **12 tests verdes** |

La diferencia con "tener más cuidado" es que **estos no dependen de que nadie se
acuerde**: el replay se corre ante cualquier cambio en `src/trend/` y el test de
paridad corre solo en cada commit.

**Desde que existen, el patrón no volvió a aparecer en el trend.**

## Qué quedó sin resolver

**El mecanismo cubre el trend, no todo el proyecto.** El replay ata la estrategia
viva; `simlab_paridad` ata el motor de simulación. Pero si mañana alguien escribe
una herramienta nueva que reimplemente otra cosa, **el Mandamiento 13 es una regla
escrita, no un candado automático**: alguien tiene que acordarse de aplicarla.

O sea que la causa raíz está mitigada donde más duele, y sigue abierta en general.
Es honesto decirlo: **se pasó de "nada lo ata" a "lo importante está atado"**, no
a "no puede volver a pasar".

---

## La lección, en una línea

> **Si escribís dos veces la misma lógica, escribí también lo que las obliga a dar
> el mismo resultado — o vas a descubrir que divergieron el día que el número te
> importe.**

Y la segunda, que es del conjunto y no de ningún caso:

> **"Voy a tener más cuidado" no es una acción preventiva.** Si la prevención
> depende de que alguien recuerde algo, no es prevención: es una intención con
> buena reputación.
