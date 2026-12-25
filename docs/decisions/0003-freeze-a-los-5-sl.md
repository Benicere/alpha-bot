# 0003 — Un par se congela a los 5 SL seguidos, no antes
> Clase: HISTÓRICO · Estado: VIGENTE (estrategia de funding, apagada desde el 13/06/2026) · Fecha: 16/05/2026
> Origen: `CLAUDE.md` > "Validación cuantitativa del threshold de freeze", movida acá el 03/12/2026.

## Contexto
Durante la racha de CRV/AAVE de mayo de 2026 (ver
[postmortem](../postmortems/2026-05-13_crv_aave_lluvia_macro.md)) se evaluó bajar el umbral del
freeze de 5 a 3 SL consecutivos.

## Decisión
El umbral queda en 5 SL consecutivos sin rebote (TP o time exit).

## Por qué
Backtest sobre 3.542 trades históricos (P15/P97/SL1.5/TP8, 6 años):
- 313 rachas de ≥3 SL; entre 80 y 95% de las rachas largas terminaron con un WIN siguiente.
- 5 → 3: se ahorran $1.479 en SL pero se pierden $2.662 en WINs (neto −$1.183, 33% del edge).
- 5 → 4: neto −$782 (22% del edge).

Con sizing dinámico + compounding, el freeze "cuesta" 9% en datos limpios, pero esos datos no
contienen eventos tipo ARIA: es la prima del seguro contra catástrofes que el backtest no ve.

## Consecuencias
No se baja el umbral por rachas cortas observadas. `tests/health/test_frozen_pairs.py` ata el 5.

## Qué la reabriría
Un backtest con datos que incluyan colapsos tipo ARIA donde otro umbral dé mejor neto.
