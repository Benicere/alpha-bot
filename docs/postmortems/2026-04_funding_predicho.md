# El funding predicho — dos meses guardando el pronóstico en vez del dato

**Severidad**: alta · **Detectado por**: comparación contra la fuente oficial
**Fuente**: `CLAUDE.md` > "Auditoría integral del 10/06/2026", `ROADMAP.md`
(entrada 10/06)

---

## Qué pasó

El recolector guardaba en `funding_rates` la **predicción** del funding
(`premiumIndex`, que Binance publica congelada unas ocho horas antes) en lugar de
la **tasa efectivamente liquidada**. La tabla se llenaba puntualmente, con datos
que parecían correctos y no lo eran.

## Cuándo

| | |
|---|---|
| Se introdujo | no quedó registrado con precisión |
| Se detectó | 10/06/2026, en una auditoría integral |
| **Vivió** | **~2 meses** (estimado; la fecha exacta de inicio no se documentó) |

*El campo "se introdujo" queda sin dato a propósito. Que no se sepa cuándo empezó
es en sí un hallazgo: no había forma de detectar el cambio.*

## Cómo se detectó

**Comparando la base contra la fuente oficial.** No fue casualidad como el
collector zombie: fue una auditoría que se propuso verificar los datos contra
Binance en vez de confiar en que estaban bien.

El resultado no dejó lugar a dudas: **ningún valor de la base coincidía con el
oficial.** No era un desfasaje de algunos registros ni un problema de redondeo —
era otra serie de datos.

**Este es el punto que más enseña del incidente.** Todos los chequeos que
existían daban verde:

| Chequeo | Qué veía |
|---|---|
| ¿La tabla se actualiza? | Sí, cada 8 horas, puntual |
| ¿Hay huecos? | Ninguno |
| ¿Los valores son plausibles? | Sí, del orden de magnitud correcto |
| **¿Los valores son los correctos?** | **Nadie lo preguntaba** |

*Frescura no es corrección.* Un dato puntual, completo y verosímil puede ser el
dato equivocado, y ninguna cantidad de vigilancia sobre la frescura lo detecta.

## Cuánto costó

**En decisiones tomadas con datos falsos: mucho.** El funding era la señal
central de la estrategia de entonces. Cada decisión de esos dos meses se tomó con
un pronóstico en lugar del hecho.

**En trabajo de reparación, medido:**

| | |
|---|---|
| Valores oficiales insertados | **96.910** |
| Valores corregidos | **1.134** |
| Reparados en la base local | 1.031 |

**En plata directa: no se puede saber.** La estrategia de funding ya venía dando
resultados pobres, y este incidente es una de las razones por las que los números
de referencia de esa época quedaron marcados como **cota optimista**, no como
medición. No hay forma de separar cuánto del mal resultado fue el bug y cuánto la
estrategia.

## Por qué fue posible

Dos condiciones que se combinaron:

1. **La API de Binance ofrece dos cosas parecidas con nombres parecidos.** El
   `premiumIndex` y la tasa liquidada son campos distintos del mismo dominio; uno
   es un pronóstico y el otro un hecho consumado.
2. **Nada comparaba la base contra el exterior.** Todo el monitoreo era interno:
   ¿llegaron filas?, ¿a tiempo?, ¿sin huecos? Ninguna pregunta salía del sistema
   a contrastar con la realidad.

Es la misma firma que las otras cinco apariciones del patrón del proyecto —*la
herramienta asume ≠ el sistema hace*— y por eso este incidente aparece también en
la tabla del Mandamiento 13, como el caso #2.

## Qué lo arregló

- La reparación de los datos históricos (los 96.910 + 1.134 de arriba).
- El collector pasó a guardar la tasa liquidada.

## Qué lo previene

**`check_funding_matches_official()`** en `tools/ops/healthcheck.py`
(verificado el 11/09/2026: línea 261, consultando
`fapi.binance.com/fapi/v1/fundingRate`).

Corre por cron cada hora, toma el último funding de BTC de la base y lo compara
con el oficial. Un request por corrida. **Si el bug reaparece en cualquier forma
—valores errados o timestamps corridos— alerta en horas, no en meses.**

Tiene dos detalles de diseño que valen:

- **Los fallos de red NO alertan.** "No pude preguntar" no es lo mismo que "no
  coincide", y confundirlos convertiría cada hipo de conexión en una falsa alarma.
- **Compara valores, no frescura.** Es exactamente el chequeo que faltaba.

## Qué quedó sin resolver

**El chequeo cubre BTC, no los 36 pares.** Es una muestra, no una verificación
completa: si el bug volviera afectando solo a un par que no es BTC, no se
detectaría.

Fue una decisión consciente —un request por hora contra 36— y sigue siendo
razonable mientras el bot opere BTC y ETH. **Si algún día el universo crece, este
chequeo queda corto** y hay que revisarlo.

---

## La lección, en una línea

> **Frescura no es corrección.** Vigilar que los datos lleguen a tiempo no dice
> nada sobre si son los datos correctos, y las dos preguntas necesitan
> mecanismos distintos.

El corolario práctico: **el único chequeo que detecta este tipo de error es el que
sale del sistema y compara contra la fuente.** Todo lo demás mira el reflejo.
