# Experimento 01 — Percentil POR PAR (pre-registrado 11/06/2026, antes de escribir código)

## Hipótesis

La receta original medía "qué tan extremo" está el funding de cada moneda contra
un pool GLOBAL (las 36 juntas). Eso mezcla distribuciones: lo que para DOGE es un
martes normal, para BTC es un extremo histórico. Hipótesis: midiendo cada par
contra SU PROPIA historia (percentil por par, calculado solo con datos de train
de cada fold — sin look-ahead), las señales se vuelven comparables entre pares y
el edge de mean reversion podría aparecer donde la vara global lo diluía.

## Criterio de muerte (FIRMADO ANTES DE CORRER — no se renegocia)

1. **Screening (agregado 2020-2026, walk-forward estricto, fees 0.14% RT, SL
   honesto, universo de 36 por mérito):** si NINGUNA familia de configs
   (vecindad de 3+ configs contiguas, no una sola fila) alcanza
   **PF_mean ≥ 1.3 con consistency ≥ 60% y ≥ 400 trades**, en NINGUNA dirección
   → **MUERTO. Sin zoom, sin "un parámetro más", sin segunda vuelta.**
2. **Estabilidad (solo si pasa 1):** la familia ganadora se re-corre en split A
   (2020-2022) y split B (2023-2026). Si el PF de B cae por debajo de 1.2, o el
   óptimo salta de zona del grid entre períodos → **MUERTO.**
3. **Stress (solo si pasa 2):** Monte Carlo modo bloque + golive_criteria. Si el
   P90 del MaxDD supera el circuit breaker (18%) → **MUERTO.**

Nota anti-trampa: una "familia" exige vecindad plana (los vecinos del grid con
métricas parecidas). Una fila solitaria con PF alto rodeada de serrucho es ruido
por definición y NO cuenta como aprobado.

## Método

- `fit_funding_thresholds(per_pair=True)`: thresholds y pool ordenado POR
  SÍMBOLO, calculados solo con el train del fold (mismo rigor anti-leakage que
  el modo global). `classify_signals_in_window` evalúa cada par contra su vara.
- Flag `--per-pair-percentiles` en el sweep; CSVs con sufijo `_perpair`.
- Mismo grid direccional vigente de `sweep_grid.yaml` (long 4.320 / short 4.320 /
  both 128 por período). Mismos datos verificados (funding settled oficial).

## Resultados

**Screening agregado corrido el 11/06/2026** (8.768 configs, 79 folds estrictos,
CSV `reports/sweeps/sweep_results_20260611_perpair.csv`):

| Dirección | Configs que cumplen el triple piso (PF≥1.3, cons≥60%, ≥400 trades) | Mejor PF (≥400 tr) |
|---|---|---|
| long_only | **0** | 1.325 (cons 49 — no llega) |
| both | **0** | 0.951 |
| short_only | 8 filas | 1.490 (cons 61) |

Análisis de las 8 filas de short_only: NO forman familia válida.
- El único trío contiguo ≥1.3 es {P95/lb3 SL3/TP4 H48, P95/lb4 SL3/TP4 H48,
  P95/lb4 SL3/TP4 H72} — pero el tercero es un **duplicado degenerado** del
  segundo (1.142 vs 1.147 trades: con TP4/SL3 casi nada vive más de 48h, H48
  y H72 producen el mismo set de trades). Son 2 configs reales, no 3+.
- La vecindad NO es plana: en P95/lb4/H48, el 1.46 está en la **esquina del
  grid** (SL=3 es el máximo del grid, TP=4 el mínimo) y cae a 1.24/1.17 en un
  paso en toda dirección no-degenerada, con consistency 63→52-58→bajando.
- pf_std 1.25 sobre media 1.46 (folds de 0.17 a 6.1): la media está sostenida
  por folds outlier, no por regularidad.
- Patrón conocido: el óptimo SHORT fugándose al borde del grid es exactamente
  la firma documentada del lado SHORT en la campaña del 10-11/06.

**Decisión de protocolo**: stage 1 no pasa limpio, pero la ambigüedad está en
el texto del criterio ("3+ contiguas" vs duplicado degenerado). Para que el
veredicto sea inapelable se corre el **desempate de etapa 2 ya pre-registrado**
(splits A 2020-2022 / B 2023-2026, solo short_only): si PF_B < 1.2 o la zona
óptima salta → MUERTO bajo cualquier lectura. Si pasa, se escala al autor con
la nota del stage 1 borderline. Lanzado 11/06.

## Veredicto (cerrado 11/06/2026, ~19:00 UTC)

**MUERTO.** El desempate de splits disparó la condición pre-registrada de salto
de zona:

| Período | Óptimo del grid | PF | Consistency |
|---|---|---|---|
| Split A (2020-22) | P88-92 / lb3-6 / TP6-14 | ~2.0 | 53-72% |
| Split B (2023-26) | P95 / **lb2** / TP8 / H48 | 12-13.5 (outliers) | 33-40% |
| Agregado | P95 / lb3-4 / **TP4** / SL3 | 1.38-1.46 | 62-63% |

El óptimo vive en una zona DISTINTA en cada período (mismo síntoma que mató al
SHORT global en la campaña: la zona baila). En la zona candidata, el split B da
PF 1.95-2.43 pero con consistency 24-41% — la media la sostienen folds outlier
(PF de fold hasta >10), no regularidad. Sumado al stage 1 borderline (esquina
de grid + duplicado degenerado), EXP-01 queda MUERTO sin renegociación.

Lección: medir cada par contra su propia historia genera MÁS señales y mejores
picos aparentes, pero no estabiliza la zona óptima — el problema de fondo de la
tesis (el funding extremo no predice reversión operable neta de fees) no era la
vara global.
