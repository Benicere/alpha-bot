# ALT-01 — Carry delta-neutral (CERRADO: PASA)

Este experimento se corrió como EXP-03 de la serie anterior. Para no duplicar
contenido (regla "una cosa, un lugar"), el expediente completo —pre-registro,
resultados por año, advertencia de capital y stress tests— vive en:

**`reports/experimentos/03_carry_delta_neutral.md`**

Resumen ejecutivo (12/06/2026):

- **Veredicto: PASA su criterio pre-registrado Y los stress tests.**
- APY neto mediano 16.5% simulado → **~8-11% real** (la mitad del capital queda
  en la pata spot). Todos los años 2020-2026 positivos; peor año +5.3% (bear 2022).
- De cada 12 meses gana ~11, pierde ~1 (peor mes histórico -0.75%).
- Stress: costos x3 sigue positivo; bootstrap 5.000 años → 0% negativos;
  maxDD histórico -1.46%.
- Prototipo: `tools/analysis/carry_prototype.py`.

**Bloqueante para implementarlo**: el bot no tiene infraestructura spot
(conexión spot en executor, apertura atómica de 2 patas, manejo de base).
Decisión estratégica del autor. Riesgos no-direccionales: margen de la pata
short en squeezes, riesgo de exchange único.

## IMPLEMENTADO Y CORRIENDO EN PAPER (13/06/2026)

El autor, con server pago por 1-2 meses, decidió implementarlo y dejarlo
corriendo en vivo (paper) para ver su rendimiento real. Hecho:
- Módulo operable `src/carry/` (core puro + live de 2 patas + portfolio + loop),
  entry point `src/carry_main.py`, tablas `carry_positions`/`carry_snapshots`.
- El VPS corre el carry desde el 13/06 con $1000 en paper; día 0 abrió BTC
  ($500/pata, base spot-perp -0.05%). Cobra funding cada 8h.
- Paper usa precios reales spot+perp y funding settled; live (con keys) tiene
  apertura atómica de las 2 patas. 17 tests, suite 199.
- Detalle completo en CLAUDE.md (bloque ESTADO ACTUAL) y ROADMAP (Hecho 13/06).
A vigilar: que el APY real del paper se acerque al ~8-11% del backtest.
