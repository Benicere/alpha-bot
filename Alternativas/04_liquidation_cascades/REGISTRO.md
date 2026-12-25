# ALT-04 — Reversión post-cascada de liquidaciones (pre-registrado 12/06/2026)

> Firmado ANTES de correr cualquier backtest.

## Hipótesis

Cuando el precio cae rápido, las liquidaciones forzadas de longs apalancados
venden al mercado SIN mirar el precio — es venta mecánica, no informada. Esa
sobre-extensión se recupera parcialmente en las horas siguientes una vez que la
cascada termina. Es venta de pánico de un vendedor que no elige: comprársela
suele ser buen negocio. A diferencia de la tesis de funding (que esperaba que
una multitud POSICIONADA revierta), acá el disparador es un evento mecánico
puntual y observable en velas: caída fuerte + volumen anómalo en pocas horas.

## Criterio de muerte (FIRMADO ANTES DE CORRER — no se renegocia)

Es una mecánica DIRECCIONAL (compra el dip post-cascada), así que rige la vara
histórica del proyecto, la misma que mató a la tesis predictiva:

1. **Screening (2020-2026, velas verificadas de la DB, fees 0.14% RT)**: alguna
   familia de configs (3+ contiguas, vecindad plana) con **PF ≥ 1.3,
   consistency mensual ≥ 60% y ≥ 400 trades** → si ninguna, **MUERTO**.
2. **Estabilidad**: split A (2020-2022) vs B (2023-2026). PF_B < 1.2 o salto de
   zona del grid → **MUERTO**.
3. **Frecuencia**: ≥ 8 trades/mes promedio en el período reciente (la cuenta
   del post-mortem: sin frecuencia no hay negocio) → **MUERTO**.
4. **Stress**: bootstrap por bloques; P90 del maxDD ≥ 18% → **MUERTO**.

## Método

- Detector de cascada en velas 1h (proxy de liquidaciones, porque el histórico
  oficial de liquidaciones no existe público; el supuesto queda anotado):
  caída acumulada ≥ X% en N horas + volumen de la ventana ≥ K veces la mediana
  móvil de 7 días. Grid pre-fijado: X ∈ {4, 6, 8, 10}%, N ∈ {1, 2, 3} horas,
  K ∈ {3, 5, 8}.
- Entrada: LONG al cierre de la vela que completa la condición. Salida por
  SL ∈ {1.5, 2, 3}%, TP ∈ {2, 4, 6}%, max hold ∈ {6, 12, 24} horas — lo que
  ocurra primero. Universo: los 36 pares por mérito.
- Sin look-ahead: la mediana de volumen solo usa datos pasados.
- El grid NO se expande después de ver resultados.

## Resultados (corrido 12/06/2026)

Screening completo: 972 configs (36 detectores × 27 salidas), 2020-2026, 36
pares, motor real del proyecto (`_simulate_trades`, SL honesto, fees 0.14% RT).
CSV: `cascades_results.csv`.

- **Configs que cumplen el triple piso: 0.**
- La mejor fila: drop 10%/1h/vol×8, SL1.5/TP6/H12 → PF 1.32, consistency 38%,
  **127 trades en 6 años** (~1.8/mes).
- El mejor detector encuentra solo 284 cascadas en 6 años × 36 pares: las
  cascadas violentas de verdad son eventos raros, y las versiones más blandas
  del detector (drop 4-6%) generan miles de señales pero con PF < 1.1 (caída
  normal, no pánico mecánico).

## Veredicto (cerrado 12/06/2026)

**MUERTO en screening.** Falla el triple piso (consistency 38% vs 60%) y la
frecuencia (1.8 trades/mes vs ≥8 pre-registrado) — la misma cuenta que mató a
la tesis predictiva: aunque el PF marginal fuera real, no hay volumen de
eventos para que pague. El borde del grid (drop 10% = máximo, vol×8 = máximo)
sugiere además que lo poco que hay vive en los extremos más raros todavía.
