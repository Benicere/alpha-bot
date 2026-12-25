# tests/health/ — Salud del código

Tests que verifican que el **código operativo del bot funciona correctamente**.
Validan el motor: que el circuit breaker dispare, que el freeze cuente bien, que
el executor abra trades con la quantity correcta, que el PF se calcule sin bugs.

Son **unitarios y deterministas**: mockean `src.db`, no tocan DB real ni red,
corren en <2 segundos. Un fallo acá significa **el bot tiene un bug**.

Correr solo este grupo:

```
.venv/Scripts/python.exe -m pytest tests/health -q
```

La cantidad no se escribe a mano (se desactualiza): `.venv/Scripts/python.exe -m pytest --collect-only -q tests/health`. Los otros grupos están en `tests/stress/`
(validación estadística), `tests/e2e/` (contra una base de verdad) y `tests/` raíz
(las estrategias: el trader DeepSeek que corre hoy y el trend archivado).

## El manual para levantar todo

| Archivo | Qué protege |
|---|---|
| `test_manual_levantar.py` | Que `docs/MANUAL.md` no quede viejo: scripts, módulos, servicios y puertos que nombra tienen que existir. Fija además los tres bugs que se encontraron al escribirlo |
| `test_cargar_token_telegram.py` | El lanzador que carga el token de Telegram en el VPS: que el token viaje por la entrada estándar y nunca como argumento, que el filtro anti-BOM deje pasar los dos puntos del token, que pregunte a Telegram antes de tocar el VPS, que no reinicie entre las 16:00 y las 17:30 de Nueva York y lo decida antes de escribir, que el `.env` de allá quede con una sola línea y permisos 600, y que el `.bat` devuelva el error |
| `test_hook_precommit.py` | Que el hook de pre-commit **frene** el commit cuando los tests fallan. Lo corre de verdad con un Python falso. Del 09/09 al 21/11/2026 no frenó ninguno: miraba el código de salida de `tail`, no el de pytest |
| `test_revisar_condiciones.py` | El revisor de la pestaña Coherencia (`tools/ops/condiciones.py`): que no vea el peso de después (si lo viera, "encontraría" que la condición se cumplió para que la historia cierre), que "¿lo hizo?" lo decida la cuenta con el umbral de 1 punto (incluido "hizo lo contrario", el caso del oro del 17/11/2026), que una respuesta mal armada vuelva al revisor, y que si no contesta quede como "no se sabe" y no se reintente para siempre |
| `test_tablero_llm_estructura.py` | La forma del tablero del 3010 (pestañas, formato v2beta1): que cada panel esté en exactamente una pestaña (si no, no se ve y Grafana no avisa), que los nombres de pestaña den una dirección completa (sin tildes), que todas las consultas usen la base del túnel, que una línea de referencia fija no esté fuera de la escala de su gráfico (el "5 contra 1" en % tuvo la de $1.000 del 11 al 14/11/2026), que cada cartera tenga su color fijo en cada gráfico de líneas, el mismo en todos y sin repetir (la 6 heredó el violeta de la 1 hasta el 18/11/2026) y que la versión de Grafana esté fija |
| `test_tablero_precios.py` | El tablero "Precios" del 3010 (Yahoo Finance con el plugin Infinity): que no use la base, que su fuente de datos solo pueda hablar con Yahoo y con el símbolo codificado en la dirección, que los cuadros que reusan datos apunten a un panel que consulta, que las variables entren a las expresiones de los menús sin poder cambiarlas (y que ninguna variable interna se llame como una del tablero: así quedó vacío el menú Activo el 21/11/2026), que el gráfico use la vela calculada, que la versión del plugin esté fija y que el link desde el tablero de las carteras no esté roto |

## El chat de la maqueta

| Archivo | Qué protege |
|---|---|
| `test_reino_chat.py` | Que ningún secreto salga de la PC (incluye un test contra el `.env` y el repo reales), que una página ajena no pueda usar el servidor local, que preguntar no deje a EXP-04 sin plata, y que una animación mal armada no llegue a la maqueta |
| `test_reino_foto.py` | Que `tools/reino/foto_datos.py` reemplace la única línea de `DATOS` del HTML de la maqueta y no toque nada si encuentra cero o dos |

## El bot y su operación (comunes a las estrategias)

| Archivo | Qué protege |
|---|---|
| `test_exit_loop.py` | El lazo que **maneja plata**: que el PnL llegue al portafolio, que cada SL consulte el freeze, la semántica del apagado limpio, y que `max_open_positions: 0` nunca abra |
| `test_shutdown_y_liquidez.py` | El freno de mano del operador (archivo `STOP`, con ruta absoluta) y el filtro de liquidez |
| `test_daily_summary.py` | El resumen de Telegram. Impide que vuelva el bug del doble descuento de fees |
| `test_sensores.py` | Los tres sensores de contexto. Fija que la MA200 **incluya** el precio de hoy, igual que `src/trend/core.py` |
| `test_status_por_estrategia.py` | Que el diagnóstico se adapte a la estrategia activa (trader DeepSeek, trend o carry) y no se caiga con tablas archivadas |

## Observabilidad (los SLOs)

Estos no protegen una decisión de trading: protegen la capacidad de **darse cuenta**
de que algo anda mal. Su modo de falla más caro no es callarse cuando hay un
problema, sino gritar cuando no lo hay — una alerta que salta seguido entrena a
ignorarla, y ahí se pierden las dos.

| Archivo | Qué protege |
|---|---|
| `test_metricas.py` | Que **medir nunca rompa lo medido**: con la base caída o la tabla ausente, el bot sigue decidiendo igual |
| `test_alertas_slo.py` | Que las alertas de SLO **no salten de más**: un pico aislado, un error suelto o pocas muestras no alertan; una violación sostenida sí |
| `test_errores_recientes.py` | Que "errores recientes" signifique **recientes**: la ventana es de tiempo, no de líneas. Cinco errores de agosto no cuentan |

## Cuando el mundo de afuera falla

**Mejor no operar que operar con basura.** Un ciclo salteado cuesta un día de
demora; una orden calculada sobre datos incompletos cuesta la orden, su costo, y
el costo de deshacerla.

| Archivo | Qué protege |
|---|---|
| `test_mundo_que_falla.py` | Que el bot **no opere si falta el precio de un símbolo** (antes emitía las órdenes al revés), que valide el precio donde hace la división, que reconcilie contra el exchange al arrancar, y que un fallo de Telegram no tumbe una orden |

## Riesgo y ejecución

| Archivo | Qué protege |
|---|---|
| `test_can_open_trade.py` | El gatekeeper de los 7 chequeos antes de abrir un trade |
| `test_circuit_breaker.py` | El freno de emergencia (trigger, expiración, persistencia) |
| `test_frozen_pairs.py` | Freeze a los 5 SL consecutivos, las 3 condiciones de unfreeze |
| `test_executor_open_position.py` | quantity = stake/price SIN leverage, SL/TP simétricos |
| `test_compute_stake.py` | El position sizing: que respete el cap y los slots libres |
| `test_exit_logic.py` | Decisión pura de SL/TP/time |
| `test_portfolio_accounting.py` | Invariante contable: cash + posiciones = equity |

## Señales, datos y utilidades

| Archivo | Qué protege |
|---|---|
| `test_collector_startup.py` | Detecta bugs estilo "collector zombie" (NameError silencioso) |
| `test_metrics.py` | Cálculo de PF, win rate, edge, drawdown |
| `test_strength_formula.py` | La fórmula de strength (propiedades invariantes) |
| `test_long_only_filter.py` | Que el signal loop descarte los SHORT cuando `long_only` está activo |
| `test_pairs_registry.py` | El registro de pares carga bien desde `config/pairs.yaml` |
| `test_logging_format.py` | Formato text y json de los logs |
| `test_ml_deshabilitado.py` | El ML está apagado pero `src/main.py` lo importa: si ese import se rompe, el bot no levanta |

## Estrategias archivadas (siguen cubiertas)

| Archivo | Qué protege |
|---|---|
| `test_carry_core.py` | La lógica pura del carry delta-neutral (EXP-03) |
| `test_carry_executor.py` | Su adapter de ejecución de dos patas |
