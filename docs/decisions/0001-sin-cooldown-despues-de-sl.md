# 0001 — No hay cooldown por par después de un stop loss
> Clase: HISTÓRICO · Estado: VIGENTE (estrategia de funding, apagada desde el 13/06/2026) · Fecha: 13/04/2026
> Origen: `CLAUDE.md` > "Decisión: NO implementar cooldown después de SL", movida acá el 03/12/2026.

## Contexto
En los primeros 16 trades de paper trading se vieron rachas de 3 SL seguidos en el mismo par
(ARIA LONG en 2 h, BULLA SHORT en 3 h). Se evaluó bloquear el par después de un SL hasta el
próximo cobro de funding (00/08/16 UTC).

## Decisión
No se implementa el cooldown. El bot sigue entrando mientras la señal esté activa.

## Por qué
- BULLA SHORT tuvo 3 SL seguidos (−$24) y después un TP (+$38,50): neto +$14,43. El cooldown
  habría impedido ese TP. La persistencia es parte del edge, no un bug.
- Con win rate ~37%, rachas de 3-5 SL son estadísticamente normales.

Alternativas descartadas:
- **Dar vuelta la dirección** (SHORT si el LONG pierde seguido): contradice la tesis de reversión;
  sería sumarse a la multitud.
- **Subir el SL de los LONG a 2%**: el 1,5% salió del sweep de 6 años; cada pérdida sería 33% mayor
  sin beneficio demostrado.
- **Dar más peso al min_hold que al SL**: equivale a desactivar el SL 8 h (pérdidas sin tope).

## Consecuencias
Regla: no tocar SL/TP ni agregar cooldowns por rachas cortas. La protección contra un par roto
es el freeze de 5 SL ([0003](0003-freeze-a-los-5-sl.md)), no un cooldown. `src/backtest/engine.py`
cita esta decisión ("equivale a desactivar el SL por 8h").

## Qué la reabriría
Un backtest validado (walk-forward, sin look-ahead) donde el cooldown mejore el resultado neto.
No una racha observada en paper.
