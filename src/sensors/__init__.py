"""
Sensores de contexto de mercado (NO actuadores).

Estos modulos detectan condiciones del entorno (macro, regimen, eventos) y mandan
alertas informativas por Telegram. NO modifican comportamiento del bot.

El proposito es psicologico/operativo: que el dueno del bot sepa cuando esta lloviendo
y no entre en panico durante rachas malas que en realidad son macro, no bug.

- macro_detector.py: promedio de percentiles de la whitelist (todos cargados a un lado?)
- btc_regime.py: BTC cruzo SMA-200? Cambio de regimen bull/bear?
- macro_calendar.py: eventos economicos US de alto impacto (PPI, CPI, FOMC) en proxima fecha

Los sensores se llaman desde el signal_loop una vez por ciclo (1h). Cada sensor mantiene
en memoria su ultimo estado para no mandar alertas duplicadas.

INVARIANTE CRITICO — leer antes de modificar:
======================================================================
Los sensores NO son thread-safe ni asyncio-safe. Mutan estado interno
(self._current_state, self._last_alert_at, self._alerted, etc.) sin
locks. Esto es seguro HOY porque:

  1. Se invocan desde un unico loop (signal_loop), una vez por ciclo.
  2. Las llamadas son secuenciales dentro del ciclo (evaluate() del
     macro_detector termina antes de empezar el de btc_regime).

Si en algun momento se decide:
  - Llamar a evaluate() desde multiples coroutines en paralelo, O
  - Compartir una instancia de sensor entre signal_loop y otra task,
  - Agregar threads que toquen sensor state,

entonces hay que agregar asyncio.Lock alrededor de cada evaluate() y
de las mutaciones de estado. Sin lock, hay race conditions silenciosos
(alertas duplicadas, _last_alert_at corrompido, etc.).
======================================================================
"""

from src.sensors.macro_detector import MacroDetector
from src.sensors.btc_regime import BtcRegimeWatcher
from src.sensors.macro_calendar import MacroCalendar

__all__ = ["MacroDetector", "BtcRegimeWatcher", "MacroCalendar"]
