# Historial de Sweeps

## 2026-06-10/11 — Campaña de re-derivación post-auditoría (EN CURSO)

**Motivo:** la auditoría integral del 10/06 invalidó los números de referencia: el backtest tenía el SL desactivado durante el min_hold (más optimista que el bot real), el collector vivo guardaba predicciones de funding en vez de tasas liquidadas, y el Monte Carlo del sizing incluía SHORTs fantasma. Decisión del autor: corregir TODAS las fuentes de verdad primero (hecho: engine con SL real, funding settled oficial para todo el universo, velas completas) y re-derivar parámetros desde cero sobre la base corregida.
**Universo:** 36 pares re-derivados POR MÉRITO el 10/06 (filtros reales contra Binance: $20M+ vol, 3+ años historia; sale ENJ por colapso de volumen, entran 18). Datos: funding settled oficial 2019-2026 + velas 1h completas hasta el 10/06.
**Modo:** `--strict-walk-forward`, 3 períodos en paralelo × 3 direcciones cada uno (formato nuevo de sweep_grid.yaml):
- Agregado 2020-04 → 2026-06
- Split A 2020-01 → 2022-12 | Split B 2023-01 → 2026-06 (sin solapamiento, sin leakage: percentiles solo con train de cada fold)

**Grids:** long_only 4.320 combos (P_long [4-15] × lb [2,3,4,6] × SL [1.0-3.0] × TP [4-14] × hold [24-72] × min_hold [0,4,8]); short_only espejo 4.320 (P_short [80-95]) — primera vez que el SHORT se examina AISLADO; both 128 (sanity check).
**Fees:** 0.05% taker + 0.02% slippage por lado (0.14% RT), SL activo desde el minuto 0 (paridad con bot vivo blindada por tests).
**CSVs:** `sweeps/sweep_results_20260611.csv` (agregado), `_20260611_20200101_20221231.csv` (split A), `_20260611_20230101_end.csv` (split B). Duración real: 4,2h (3 procesos en paralelo).

**RESULTADO (11/06/2026): NO HAY GANADOR OPERABLE. La familia de estrategia no muestra edge bajo el simulador honesto.**

| Vista | Mejor candidato | PF | Cons% | Problema |
|---|---|---|---|---|
| Config vigente (LONG P12 lb4 SL1.5 TP10 H48/8) | — | **0.85 / 0.91 / 0.85** (agg/A/B) | 27-37% | **Pierde.** El PF≈1.75 de referencia era artefacto de los 3 bugs |
| Mejor LONG (cualquier config, cualquier período) | P15 lb6 SL3 TP8 (agg) / P10 lb2 (A) / P8 lb3 (B) | 1.02-1.19 | 51-67% | Nunca cruza 1.3; óptimo salta de zona en cada período |
| Mejor SHORT | P95 lb4 SL3 TP8 H72/0 (agg, 14 folds) / P95 lb4 (A) / P80 lb2 (B) | 1.21 / ~1.5 / 1.18 | 71/89/66% | El de A tiene 9 folds; el percentil salta 95→80 y el lookback 4→2 entre períodos; en el período reciente (el que importa) PF 1.18 |
| BOTH (sanity) | — | sin candidatos >1.3 estables | — | Confirma que long+short no supera a las partes |

**Lectura:** win rate real con SL siempre activo ≈ 18-20% en LONG (vs 37% asumido por la referencia vieja) — el SL honesto corta la mayoría de los trades que el simulador viejo dejaba "aguantar" 8 horas. El lado SHORT aislado (primera vez examinado) tampoco tiene punto dulce estable. Con fuentes de verdad corregidas (SL real + funding settled oficial + universo por mérito de 36 pares), **el edge que justificaba el proyecto no aparece en ninguna dirección**.

**Decisión tomada (alineada con las reglas del proyecto):** NO se efectiviza ninguna config (efectivizar PF 1.2 inestable = optimizar ruido), NO se re-deriva whitelist (sin estrategia no hay ranking que valga), NO se reconstruye el VPS con "config nueva" (no existe). Los stress tests y criterios de go-live no aplican a candidatos que ya mueren en el filtro de PF/estabilidad. La decisión estratégica (repensar la tesis / explorar otras mecánicas / cerrar) es del autor — opciones detalladas en ROADMAP.


Cada corrida del sweep estricto se registra acá con su contexto, grilla usada, ganador elegido y por qué se corrió.
El CSV completo de cada corrida está en `reports/sweeps/sweep_results_YYYYMMDD.csv` (los viejos con fees incorrectos están en `reports/archive/`).
Los resultados crudos se acumulan en la tabla `sweep_results` de la DB (filtrar por `run_time::date`).

---

## 2026-04-15 — Sweep estándar (con look-ahead bias)

**Motivo:** Primera corrida oficial post-arranque del bot. Grid base.
**Modo:** Standard (percentiles globales sobre todo el dataset — tiene look-ahead bias).
**Grid:**
- P_long: [3, 5, 8, 10, 15]
- P_short: [85, 90, 92, 95, 97]
- SL: [1.5, 2.0, 3.0, 4.0] | TP: [2.0, 3.0, 4.0, 6.0, 8.0] | Hold: [24,48,72]h / [2,4,8]h
- Total: 4.500 combinaciones

**Ganador elegido:** P15/P97 | SL 1.5% | TP 8% | Hold 8-24h
**Métricas reportadas:** PF=1.65, consistency=78%
**Fees usados:** 0.04% taker (incorrecto — real es 0.05%)
**CSV:** no disponible (sistema de CSV con fecha no existía)
**Estado:** DESCARTADO — tenía look-ahead bias en los percentiles globales y fees incorrectos.
**Consecuencia:** bot operó 42 días con P15/P97. Cero SHORTs en todo el período (P97 demasiado extremo). PF real en paper: 0.86.

---

## 2026-05-28 — Sweep estricto walk-forward (primer sweep honesto)

**Motivo:** Corregir el look-ahead bias del sweep anterior. Grid expandido con P_long [20,25] y P_short [75,80] porque el sweep anterior daba 0/4500 combinaciones válidas con percentiles extremos en modo strict.
**Modo:** `--strict-walk-forward` (percentiles calculados solo con datos hasta `train_end` en cada fold).
**Grid:**
- P_long: [3, 5, 8, 10, 15, 20, 25]
- P_short: [75, 80, 85, 90, 92, 95, 97]
- SL: [1.5, 2.0, 3.0, 4.0] | TP: [2.0, 3.0, 4.0, 6.0, 8.0] | Hold: [24,48,72]h / [2,4,8]h
- Total: 8.820 combinaciones | 70 folds (90d train / 30d test / 30d step)

**Ganador elegido:** P15/P75 | SL 1.5% | TP 8% | Hold 8-24h
**Métricas reportadas:** PF=1.48, consistency=83%, win rate=37%, max DD peor fold=14.74%
**Fees usados:** 0.04% taker (incorrecto — fix del 29/05/2026 llegó después de este sweep)
**CSV:** `reports/archive/sweep_results_20260528_feesviejos.csv` — **NOTA: era el CSV sin fecha que se sobreescribía; archivado con su fecha real. Tiene fees viejos (0.04%), no usar para decisiones.**
**Estado:** PARCIALMENTE VÁLIDO — metodología correcta (sin look-ahead bias), pero fees incorrectos. PF real post-fees es menor a 1.48. Pendiente re-corrida.
**Problema detectado (02/06/2026):** P75 es el borde inferior del grid de SHORT → posible que el óptimo real esté en P65 o P70. Requiere exploración.

---

## 2026-06-02 — Sweep estricto con fees corregidos + grid SHORT expandido

**Motivo:** (1) Fees corregidos a 0.05% taker (fix del 29/05/2026 en engine.py). (2) Grid de SHORT expandido con P65 y P70 porque el óptimo anterior (P75) era el borde inferior del array.
**Modo:** `--strict-walk-forward`
**Grid:**
- P_long: [3, 5, 8, 10, 15, 20, 25]
- P_short: [65, 70, 75, 80, 85, 90, 92, 95, 97]
- SL: [1.5, 2.0, 3.0, 4.0] | TP: [2.0, 3.0, 4.0, 6.0, 8.0] | Hold: [24,48,72]h / [2,4,8]h
- Total: 11.340 combinaciones

**Ganador por score:** P20/P65 | SL 1.5% | TP 8% | Hold 8-24h
**Métricas:** PF=1.33 (std 0.45, rango 0.33-2.68) | consistency 80% | win rate 35.1% | MaxDD 20.2%
**Fees usados:** 0.05% taker (correcto)
**CSV:** `reports/sweeps/sweep_results_20260602.csv`
**Estado:** COMPLETADO — pero el ganador (P20/P65) tiene **MaxDD 20.2% que supera el threshold de 18%** y P65 es borde del grid. PF honesto (1.33) pegado a la línea de 1.30. NO se eligió config todavía — se corrió split temporal para desempatar.

---

## 2026-06-03 — Split temporal (validación de estabilidad)

**Motivo:** El sweep completo dio PF pegado a 1.30, ganador con MaxDD > threshold, y planicie ruidosa. Se corrió el mismo grid sobre dos subperíodos separados para ver si el óptimo es estable en el tiempo o si el número del completo promedia dos regímenes distintos.
**Modo:** `--strict-walk-forward --date-from/--date-to`

| Período | Óptimo | PF | MaxDD | Cons% |
|---|---|---|---|---|
| 2020-2022 | P20/P85 SL1.5 TP8 | 1.57 | 20.2% | 97% |
| 2023-2026 | P10/P75 SL1.5 TP8 | 1.31 | 10.0% | 81% |

**CSV:** `reports/sweeps/sweep_results_20260603_20200101_20221231.csv` y `reports/sweeps/sweep_results_20260603_20230101_20260528.csv`
**Análisis completo:** `reports/split_comparison.md`

**Hallazgo principal:** los tres óptimos (completo, 2020-22, 2023-26) caen en **zonas distintas del grid** — P_short 65/85/75, P_long 20/20/10. Lo único estable es SL1.5/TP8/Hold24-8. El edge se achicó del período viejo (PF ~1.5-1.6) al reciente (PF ~1.2-1.3). El lado SHORT no tiene punto dulce estable.
**Estado:** COMPLETADO — pendiente decisión de config + threshold + sizing (conversación con los tres umbrales derivados al revés).
