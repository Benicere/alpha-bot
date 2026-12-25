# Experimento 02 — Señal compuesta funding + Open Interest (pre-registrado 11/06/2026)

> Firmado ANTES de correr cualquier evaluación con OI. La descarga del OI
> histórico (Binance Vision metrics, dic-2021 → hoy, tabla `open_interest_hist`)
> es adquisición de datos neutral y arrancó antes de este registro; ningún
> backtest con OI corrió todavía.

## Hipótesis

Un extremo de funding puede significar dos cosas: (a) multitud apalancada
acumulándose → revierte (nuestro edge), o (b) el mercado sabe algo → sigue de
largo (tipo ARIA). El funding solo no las distingue. El open interest sí podría:
si el OI CRECIÓ junto con el extremo de funding, hay posiciones nuevas
apalancadas amontonándose (crowding real → candidato a reversión); si el OI cae
mientras el funding se va al extremo, es des-apalancamiento/êxodo (no hay
multitud que exprimir). Exigir confirmación de OI debería filtrar los falsos
extremos que hoy ensucian el pool de señales.

## Criterio de muerte (FIRMADO ANTES DE CORRER — no se renegocia)

1. **Línea base obligatoria:** la señal compuesta se compara SIEMPRE contra la
   señal de funding sola con el MISMO grid y período. Si el filtro de OI no
   mejora el PF_mean de la mejor familia en **≥ 0.10 absoluto** Y no reduce
   trades a menos de la mitad, el OI no aporta → **MUERTO** (un filtro que no
   mueve la aguja es complejidad gratis).
2. **Screening (agregado dic-2021→2026, walk-forward estricto, fees 0.14% RT,
   universo 36 por mérito):** si ninguna familia (3+ configs contiguas, vecindad
   plana) alcanza **PF_mean ≥ 1.3 con consistency ≥ 60% y ≥ 300 trades** en
   alguna dirección → **MUERTO.** (El piso de trades baja de 400 a 300 porque el
   período es ~4.5 años, no 6 — el filtro de OI además recorta señales. Se fija
   acá, antes de ver números.)
3. **Estabilidad (solo si pasa 2):** split A (dic-2021–2023) y split B
   (2024–2026). PF de B < 1.2 o salto de zona del grid → **MUERTO.**
4. **Stress (solo si pasa 3):** Monte Carlo modo bloque; P90 MaxDD ≥ 18% →
   **MUERTO.**

Nota anti-trampa: el grid de la condición de OI se fija ANTES de correr
(abajo) y no se expande después. Si ninguna celda funciona, la respuesta es
"no funciona", no "probemos más celdas".

## Método

- Datos: `open_interest_hist` (1 punto/hora, desde dic-2021 — Vision no tiene
  metrics anteriores; el período de evaluación se acorta respecto a EXP-01 y
  eso queda asumido acá).
- Confirmación de OI pre-fijada: en el timestamp de la señal de funding,
  `oi_delta = OI_ahora / OI_hace_24h - 1`. La señal compuesta exige
  `oi_delta ≥ umbral` (el crowding se está CONSTRUYENDO). Grid del umbral:
  **{0%, +2%, +5%, +10%}** (0% = "OI al menos no cae", el resto exige
  crecimiento). Sin OI disponible en ese timestamp → la señal se descarta
  (conservador: no operar a ciegas).
- Base de señal de funding: el modo que haya quedado mejor parado en EXP-01
  (global o per-pair) con su mejor zona de grid; misma maquinaria de sweep
  walk-forward estricto.
- CSVs con sufijo `_oi`; resultados NO van a `sweep_results` (igual que EXP-01).

## Resultados (corridos 11-12/06/2026)

**Screening (dic21-26):** oi0 no mejora la base (1.44 vs 1.58) y oi10 es ruido
puro (PF 17, pf_std 79). oi2 y oi5 PASARON: familias P92-95/lb6/SL3/TP6-8 con
PF 1.70-1.90, cons 60-68%, mejora +0.2/+0.4 sobre la base (criterio: ≥+0.10).
El filtro de OI SÍ enriquece la señal — la hipótesis era correcta.

**Splits de estabilidad (la guillotina):**

| Candidato | Split A (dic21-23) | Split B (2024-26) | Condición disparada |
|---|---|---|---|
| oi5 (familia P95/SL3/TP6/H48) | PF 2.2, cons 73 | **la zona NO EXISTE** (señales insuficientes) + óptimo salta a P85/SL2/H24 (157 tr) | salto de zona |
| oi2 (familia P92/lb6/SL3/TP6/H24) | PF 1.44, cons 65, 600 tr | PF 2.3 cons 75 pero **50 trades en 2.5 años** (-92% de frecuencia); óptimo de B salta a P90/lb2/SL1/TP4 | salto de zona + señal evaporándose |

## Veredicto (cerrado 12/06/2026, ~08:00)

**MUERTO.** La condición pre-registrada de salto de zona se disparó en ambos
candidatos. El dato más revelador no es el PF sino la FRECUENCIA: la familia de
oi2 pasó de 600 trades (2022-23) a 50 (2024-26). El extremo de funding con OI
creciendo —el crowding genuino que la hipótesis buscaba— prácticamente ya no
ocurre en el mercado actual. La ineficiencia existió y está documentada en el
período viejo; hoy está arbitrada por jugadores más rápidos. No es que el
filtro no funcione: es que ya no queda casi nada para filtrar.

Con esto, **la tesis predictiva muere entera**: percentil global (campaña),
percentil por par (EXP-01) y compuesta con OI (EXP-02). El único ángulo vivo
es el carry delta-neutral (EXP-03), que NO predice — cobra.
