# Decisiones (ADR)

> **Para:** quien mantiene + IA · **Clase:** HISTÓRICO (cada archivo) · **Revisado:** 03/12/2026
> **Responde:** ¿por qué se eligió esto y qué haría reabrirlo?

Antes de re-litigar algo, buscalo acá. Cada decisión tiene contexto, alternativas descartadas y
la "causa nueva" que justificaría reabrirla. No se reescriben: si cambian, se escribe una nueva
y la vieja pasa a `REEMPLAZADA por NNNN`.

| # | Decisión | Estado |
|---|---|---|
| [0001](0001-sin-cooldown-despues-de-sl.md) | No hay cooldown por par después de un SL | vigente (funding, apagada) |
| [0002](0002-maxdd-total-18.md) | Circuit breaker por drawdown total en 18% | vigente (funding, apagada) |
| [0003](0003-freeze-a-los-5-sl.md) | Freeze del par a los 5 SL seguidos | vigente (funding, apagada) |
| [0004](0004-no-se-reemplazan-posiciones-abiertas.md) | No se reemplazan posiciones abiertas | vigente (funding, apagada) |
| [0005](0005-liquidez-por-volumen-de-futuros.md) | Liquidez por volumen de futuros | vigente (funding, apagada) |
| [0006](0006-sl-tp-al-precio-del-nivel.md) | SL/TP al precio del nivel, exits cada 2 min | vigente (funding, apagada) |
| [0007](0007-collector-solo-whitelist.md) | El collector solo recolecta la whitelist | vigente |
| [0008](0008-slos-en-postgres-no-prometheus.md) | Métricas de SLOs en Postgres, no Prometheus | vigente |

Otras decisiones que viven en otro lado, a propósito:
- **Excepciones a las reglas** (parámetros del trend en código, lo pre-registrado del trader en
  `core.py`, `patio_de_recreo/` en la raíz): [`../RULES.md`](../RULES.md) > "Excepciones vigentes".
- **Criterios de experimentos**: los pre-registros firmados de `reports/experimentos/`.
- **El reset del experimento P15/P75 (28/05/2026)**: está contado como caso en
  [`../postmortems/2026-05-28_reset_del_experimento_p15p75.md`](../postmortems/2026-05-28_reset_del_experimento_p15p75.md).
