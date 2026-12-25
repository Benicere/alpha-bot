# 0002 — El circuit breaker por drawdown total salta al 18%, no al 15%
> Clase: HISTÓRICO · Estado: VIGENTE (estrategia de funding, apagada desde el 13/06/2026) · Fecha: 15/04/2026
> Origen: `CLAUDE.md` > "Decisión: MaxDD total threshold 15% → 18%", movida acá el 03/12/2026.

## Contexto
El backtest de la mejor configuración mostraba un drawdown máximo de 17,2%. Con el umbral en 15%,
el circuit breaker habría saltado en operación normal, no catastrófica.

## Decisión
Umbral de drawdown total: 18%. El de drawdown diario queda en 8% (se había subido de 3% el
14/04/2026 por el mismo motivo).

## Por qué
Un freno de emergencia que salta en condiciones normales deja de ser de emergencia: se apaga a mano
o se ignora. No quedaron escritas otras alternativas evaluadas.

## Consecuencias
El bot tolera caídas de hasta 18% antes de frenar. Los umbrales viven en `config/user.yaml`.

## Qué la reabriría
Un backtest nuevo cuyo drawdown máximo normal quede lejos del 18% (o lo supere), o pasar a dinero
real con otra tolerancia al riesgo.
