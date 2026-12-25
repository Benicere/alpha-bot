# 0004 — No se reemplazan posiciones abiertas por señales mejores
> Clase: HISTÓRICO · Estado: VIGENTE (estrategia de funding, apagada desde el 13/06/2026) · Fecha: 11/04/2026 (aprox.; no quedó registrada)
> Origen: `CLAUDE.md` > "Decisiones de diseño importantes", movida acá el 03/12/2026.

## Contexto
Con slots limitados, una señal nueva más fuerte puede aparecer mientras hay un trade abierto.

## Decisión
Un trade abierto se respeta hasta que cierra por SL, TP o tiempo. No se compara con señales nuevas.

## Por qué
Cerrar para reabrir duplica las comisiones y mata trades en progreso que podrían terminar ganando.

## Consecuencias
Una señal fuerte puede quedar sin operar si no hay slot libre. El exit loop llena los slots
recién cuando se liberan.

## Qué la reabriría
No quedó escrito. Un backtest que muestre que rotar, neto de comisiones, rinde más.
