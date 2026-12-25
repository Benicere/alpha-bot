# 0008 — Las métricas de los SLOs van a Postgres, no a Prometheus
> Clase: HISTÓRICO · Estado: VIGENTE · Fecha: 09/09/2026
> Origen: `CLAUDE.md` > "Observabilidad: los cuatro SLOs", movida acá el 03/12/2026.

## Contexto
Hacían falta métricas para los cuatro SLOs (`docs/slos.md`) en un VPS de 961 MB que ya había tenido
30 muertes por falta de memoria en 54 días.

## Decisión
`src/utils/metricas.py` guarda las muestras en la tabla `slo_samples` (migración `a6b7c8d9e0f1`).
Las alertas salen del healthcheck que ya corría por cron, con su cooldown de 12 h.

## Por qué
Por costo de mantenimiento, no por potencia: el bot genera ~30 muestras diarias, Grafana ya estaba
conectado a Postgres, y Prometheus sería otro proceso que puede caerse en un VPS chico.

## Consecuencias
- Regla del módulo: **medir nunca puede romper lo medido**. Es el único lugar del proyecto donde
  tragar una excepción (y loguearla en DEBUG) es correcto. Está declarado en `CLAUDE.md`.
- Si la tabla no existe, los chequeos se saltean en vez de alertar.

## Qué la reabriría
Muchas más métricas o más procesos que medir, o un VPS con memoria de sobra.
