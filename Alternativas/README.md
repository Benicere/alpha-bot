# Alternativas — Serie de mecánicas candidatas (12/06/2026)

> **Este archivo es el historial oficial de la serie.** Cada mecánica vive en su
> subcarpeta con un `REGISTRO.md` que sigue siempre el mismo formato: hipótesis →
> **criterio de muerte firmado ANTES de correr nada** → método → resultados →
> stress → veredicto. Regla de la casa heredada de `reports/experimentos/`: el
> criterio no se renegocia después de ver los números.
>
> Contexto: la tesis predictiva de funding murió 3 veces con método (ver
> [00_post_mortem.md](00_post_mortem.md) y `reports/experimentos/`). Acá se
> evalúan mecánicas DISTINTAS de generación de edge.

## Tabla de la serie (actualizar con cada veredicto)

| # | Mecánica | Idea en una línea | Estado | Veredicto |
|---|---|---|---|---|
| 01 | [Carry delta-neutral](01_carry_delta_neutral/REGISTRO.md) | Cobrar el funding (long spot + short perp), no predecirlo | CERRADO | **PASA** — APY real ~8-11%, 11/12 meses ganadores, 0% años negativos |
| 02 | [Arbitraje de funding entre exchanges](02_funding_arb_exchanges/REGISTRO.md) | Cobrar el DIFERENCIAL de funding Binance vs Bybit, delta-neutral cruzado | CERRADO | **MUERTO** (APY -0.15%: los costos se comen el diferencial) |
| 03 | [Basis trade con trimestrales](03_basis_trade/REGISTRO.md) | Cash-and-carry clásico: spot vs futuro trimestral, convergencia garantizada al vencimiento | CERRADO | **MUERTO** (mediana 5.15% < earn; 6/34 trimestres negativos) — nota: versión oportunista anotada como complemento del carry |
| 04 | [Liquidation cascades](04_liquidation_cascades/REGISTRO.md) | Comprar el pánico mecánico: reversión post-cascada de liquidaciones | CERRADO | **MUERTO** (0 configs sobre el piso; 1.8 trades/mes, sin frecuencia) |

## La vara común

- Las mecánicas de **rendimiento** (01, 02, 03) compiten contra el costo de
  oportunidad: USDT en earn rinde 5-8% sin hacer nada. Y entre sí: una mecánica
  más compleja tiene que pagar su complejidad con rendimiento extra.
- Las mecánicas **direccionales** (04) compiten contra el piso histórico del
  proyecto: PF ≥ 1.3 CON estabilidad temporal entre períodos y frecuencia
  suficiente (~la cuenta del post-mortem: sin trades no hay negocio).
- Todo backtest: fees honestos, sin look-ahead, splits temporales, stress.

## Conclusión de la serie (12/06/2026)

De 4 mecánicas evaluadas con el mismo método (criterio firmado antes de los
datos, backtests con costos honestos, sin look-ahead), **sobrevivió una: el
carry delta-neutral**. Las 3 nuevas murieron en screening o contra su criterio,
así que sus stress tests no aplican (la cadena pre-registrada se corta en la
muerte — stress-testear un muerto es maquillar un cadáver). El carry ya tenía
los suyos pasados.

**El sobreviviente, en simple (capital realista, sin leverage):**

| Pregunta | Respuesta |
|---|---|
| ¿Cuánto gana por mes? | ~0.7-0.9% promedio (≈8-11% anual) |
| ¿Cuántos meses gana de 12? | ~11 ganadores / ~1 perdedor |
| ¿De cuánto es el mes malo? | -0.3 a -0.75% (el peor de 7 años) |
| ¿Aguanta bull y bear? | Sí: 2021 bull y 2022 bear, ambos positivos |
| ¿Peor racha histórica? | -1.46% de drawdown total |
| ¿Qué lo mata? | Funding estructuralmente negativo por años, o riesgo de exchange (estilo FTX) |

**Lectura honesta del conjunto**: todas las mecánicas "gratis" (diferenciales,
basis, cascadas) están arbitradas a cero para un retail con fees taker. Lo
único que queda en pie es el flujo estructural (el retail apalancado long que
paga funding), que rinde como un bono bueno, no como una máquina. La decisión
de implementarlo (requiere infra spot) es del autor.
