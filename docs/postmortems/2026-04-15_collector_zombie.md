# El collector zombie — 42 días con cuatro de cinco órganos muertos

**Severidad**: alta · **Detectado por**: casualidad, en una revisión de código
**Fuente**: el caso de estudio original (anexo al final de este archivo; antes estaba en `CLAUDE.md`), `.tex`
`sec:caso-collector-zombie`

---

## Qué pasó

El recolector de datos tenía cinco loops corriendo en paralelo. **Cuatro
murieron al arrancar y el quinto siguió andando**, así que el proceso quedó vivo,
`systemctl` decía `active`, y nadie se enteró durante seis semanas.

## Cuándo

| | |
|---|---|
| Se introdujo | 15/04/2026, en una refactorización |
| Último arranque sano | 15/04/2026 18:08:30 (el log lo registró) |
| Se detectó | 27/05/2026 |
| **Vivió** | **42 días** |

## Cómo se detectó

**Por casualidad, durante una revisión de código previa a un deploy.** No lo
encontró ningún test, ninguna alerta ni ningún panel: el sistema no tenía forma
de avisar.

Lo que llamó la atención fue una **contradicción entre dos fuentes**:

- El log decía `"Collector shut down cleanly"` **tres segundos** después del
  arranque — imposiblemente rápido para un recolector vivo.
- Pero la tabla `funding_rates` tenía 80 lecturas por par desde el 1 de mayo,
  **sin un solo hueco**. Datos perfectos cada ocho horas.

Las dos cosas no podían ser ciertas a la vez. Comparar los timestamps de tablas
distintas resolvió la contradicción:

| Tabla | Último dato |
|---|---|
| `funding_rates` | ese mismo día |
| `open_interest` | **15/04, 18:13** |
| `candles` 1h | **15/04, 17:00** |

## Cuánto costó

**En plata: cero.** Y no por diseño, sino porque tres coincidencias se alinearon:

1. El loop de funding era **el primero de la lista**, así que Python alcanzó a
   lanzarlo antes de explotar al construir el segundo.
2. El funding es **el único dato que la estrategia necesitaba** para decidir.
3. Los precios de stop loss y take profit **no los tocaba el recolector**: los
   pedía el otro loop directo a Binance cada dos minutos.

> Si el bug hubiera estado en otro lado —si el loop de funding no fuera el
> primero, o si usara la variable que faltaba— los 81 trades de esas seis semanas
> habrían sido basura. **Eso no es virtud del diseño: es suerte.**

**En confianza: mucho.** Durante 42 días el proyecto creyó tener observabilidad y
no la tenía.

## Por qué fue posible

El error puntual era trivial: una refactorización borró la línea
`data_cfg = cfg["data"]` y cuatro loops quedaron usando una variable que ya no
existía. Un `NameError` que cualquier ejecución habría mostrado.

**Lo que costó 42 días no fue el `NameError`: fue que un `except` lo tragara en
silencio**, y que el `finally` imprimiera "shut down cleanly" como si todo
hubiera terminado bien.

Y detrás de eso, la condición de fondo: **nada vigilaba los componentes por
separado**. El monitoreo era "¿el proceso de systemd está vivo?" más "¿Telegram
avisó de algo?". Los dos decían que sí.

## Qué lo arregló

Dos cambios en `src/collector/main.py`, **verificados el 11/09/2026 y siguen
ahí**:

- **Línea 74**: `data_cfg = cfg["data"]` restaurada.
- **Línea 130**: el `except` ahora loguea con `exc_info=True` y **re-lanza**. Un
  crash futuro grita con traza en vez de disfrazarse de cierre limpio.

## Qué lo previene

| Mecanismo | Estado |
|---|---|
| 4 tests en `tests/health/test_collector_startup.py` que verifican que el código compile sin nombres indefinidos y que el `except` loguee | ✅ los 4 siguen |
| `tools/ops/healthcheck.py` mirando la frescura de cada tabla, con alerta por Telegram | ✅ corre por cron |
| SLO-2 (velas frescas, alerta a las 3h) | ✅ desde el 09/09/2026 |
| 6 E2E contra PostgreSQL real que exigen que el collector **escriba de verdad** en cada tabla | ✅ desde el 09/09/2026 |

**Con el healthcheck de hoy, este incidente se habría detectado en 3 horas en vez
de 42 días.**

## Qué quedó sin resolver

**Nada de este incidente.** Es el único del expediente que se puede dar por
cerrado del todo: el bug, la condición que lo permitió y la ceguera que lo
escondió tienen los tres su mecanismo.

---

## La lección, en una línea

> **El `active` de systemd no dice nada sobre la salud interna de un proceso.**
> Por fuera era indistinguible de un bot sano; por dentro le faltaba el 80% de
> los componentes.

Y la segunda, que resultó ser la más cara del proyecto entero: **un `except` que
traga sin loguear es una bomba de tiempo.** Si vas a capturar `Exception`,
loguear con traza no es opcional. Si no vas a loguear, mejor no capturar.

---

## Anexo: el caso de estudio original

> Estaba en `CLAUDE.md` > "Caso de Estudio: El Collector Zombie". Movido acá el 03/12/2026, sin reescribir.

**Hallazgo**: durante 42 días el bot operó con el collector parcialmente roto sin que nadie lo notara. Detectado por accidente el 27/05/2026 mientras se hacía code review previa a un deploy.

### Qué se rompió

El collector tiene 5 loops asíncronos que se lanzan como tasks en paralelo en la lista `tasks = [...]` de `src/collector/main.py`:
1. `_funding_loop` — funding rates cada 1h
2. `_oi_loop` — open interest cada 5 min
3. `_candle_loop` — velas 1h
4. `listen_liquidations` — WebSocket de liquidaciones
5. `_pair_refresh_loop` — relee la whitelist cada 24h

Los loops 2, 3 y 5 usaban una variable local `data_cfg["..."]` que **nunca fue definida** en la función. Una refactorización previa había eliminado la línea `data_cfg = cfg["data"]` y nadie lo detectó. Cuando Python iba a construir las tasks 2/3/4/5, evaluaba `data_cfg["oi_interval_seconds"]` para los argumentos y tiraba `NameError`. El `try/except` exterior tragaba la excepción en silencio (no la loggeaba) y el `finally` imprimía "Collector shut down cleanly" como si todo hubiera terminado normal.

### Por qué sobrevivió 42 días sin que nadie se enterara

Tres coincidencias se alinearon para que el experimento siguiera siendo válido:

1. **El `_funding_loop` está PRIMERO en la lista de tasks** (línea 76). Python lo construye sin problemas (no usa `data_cfg`), lo lanza al event loop como `asyncio.create_task`, y la task arranca inmediatamente. Recién después, al construir el `_oi_loop` (segundo en la lista), explota el `NameError`. La task del funding ya estaba corriendo, quedó "huérfana" del `asyncio.wait` (que nunca se llegó a ejecutar) pero **el event loop la sigue ejecutando** porque sigue siendo un task activo del loop principal.

2. **El funding rate es el único dato que la estrategia necesita para decidir trades**. OI, candles y liquidations alimentan paneles de Grafana y al sensor C (BTC SMA-200), pero ninguna decisión de trading depende de ellos hoy.

3. **Los precios para SL/TP no los toca el collector**. Los toma directo el `exit_loop` con `executor.get_current_price()` cada 2 minutos, llamando a Binance live. Por eso las posiciones se cerraban con precios reales aunque las candles en DB tuvieran 42 días.

### Cómo se detectó

Durante un examen "sorpresa" del código (el autor pidió revisión crítica del proyecto antes de deployar fixes), al chequear el VPS post-deploy aparecieron señales contradictorias:

- El log decía "Collector shut down cleanly" ~3 segundos después del start, lo cual es imposiblemente rápido para un collector vivo.
- Un test directo desde Python (`asyncio.run(run_collector(...))`) reproducía `NameError: data_cfg is not defined` instantáneo.
- **PERO** la tabla `funding_rates` tenía 80 readings por par desde el 1-mayo sin un solo hueco — datos perfectos cada 8 horas.

La contradicción obligó a buscar más profundo. Comparando timestamps de distintas tablas:
- `funding_rates`: actualizado hoy.
- `open_interest`: último update el 15-abril-2026, 18:13 UTC. **Hace 42 días.**
- `candles 1h`: último el 15-abril-2026, 17:00 UTC. **Hace 42 días.**

Y revisando `logs/alpha_bot.log` (no journalctl, que ya había rotado), el último mensaje **"All collectors running. Press Ctrl+C to stop."** fue el 15-abril a las 18:08:30. Después solo aparecían tracebacks no relacionados (errores transitorios de DB en el exit_loop).

**Conclusión**: el bug se introdujo en la refactorización del 15-abril. Desde entonces, sólo `_funding_loop` corrió.

### El fix

Dos cambios en `src/collector/main.py`:

```python
# 1. Restaurar la línea que faltaba (después de log de monitoring):
data_cfg = cfg["data"]

# 2. Reemplazar el try/finally por try/except/finally para que un
#    crash futuro grite con stack trace en vez de tragar el error:
except Exception as e:
    log.error("Collector setup/run crashed: %s", e, exc_info=True)
    raise
```

Deploy: scp + `systemctl restart alpha-bot`. Sin migración de DB (no toca schema).

### Verificación post-fix (27/05/2026 06:41 UTC)

- Log `"All collectors running. Press Ctrl+C to stop."` apareció por **primera vez en 42 días**.
- WebSocket de liquidations conectado.
- OI actualizado a las 06:41 UTC (de 42 días viejo → segundos).
- Candle 1h actualizada a las 05:00 UTC (próximo cierre 07:00).
- Funding sigue normal.

### Lecciones para futuras sesiones

1. **El "active" de systemd no dice nada sobre la salud interna del bot**. El proceso estaba vivo, generaba señales, abría trades, mandaba Telegram. Por fuera era indistinguible de un bot sano. Por dentro le faltaba el 80% de los componentes.

2. **Los `try/except` que tragan errores son una bomba de tiempo**. El bug del 15-abril era un `NameError` trivial de detectar en cualquier ejecución, **pero el except del finally lo silenciaba**. La lección: si vas a capturar `Exception`, loggear con `exc_info=True` es no-negociable. Si no se va a loggear, mejor no capturar.

3. **El monitoreo actual no tiene heartbeat por componente**. Telegram avisa de trades, errores explícitos del bot principal, circuit breaker. Pero NO hay nada que diga "el `_oi_loop` no insertó nada en 6 horas". Eso es invisible. Cualquier componente puede morir silenciosamente. Pendiente: agregar un script de healthcheck que chequee freshness de cada tabla (funding_rates, open_interest, candles) y alerte por Telegram si alguna se atrasa.

4. **El experimento sobrevivió de carambola**. Si el bug hubiera estado en otra parte (ej. si `_funding_loop` no fuera el primero en la lista o si usara `data_cfg`), los 81 trades del paper trading serían basura — decisiones tomadas con funding rates congelados. Esto no es virtud del diseño, es suerte. Las decisiones de trading hoy siguen siendo válidas porque el funding sí se mantuvo fresco.

5. **Verificar siempre el estado real, no el reportado**. El status `active` de systemd, el "shut down cleanly" del log, la ausencia de errores en Telegram — todo parecía OK. La realidad estaba en los timestamps de las tablas. La regla: cuando un bot "parece estar bien", chequear empíricamente: ¿hace cuánto se actualizó cada tabla? Si la respuesta es "no sé", el monitoreo es insuficiente.
