# `tests/e2e/` — contra un PostgreSQL de verdad

**Los otros tests del proyecto simulan la base de datos.** Le dicen "cuando te
pregunten esto, contestá aquello", y eso cubre muy bien la lógica que decide. Pero
hay una familia entera de errores que no pueden ver, porque el error vive
justamente en el encuentro entre el código y la base: una columna que no existe,
una migración que no corre, una transacción que no cierra.

*Es la diferencia entre probar que la llave gira y probar que la puerta abre.*

## Cómo se corren

```bash
.venv/Scripts/python.exe -m pytest -m e2e
```

**Están excluidos por defecto** (`pytest.ini` trae `-m "not e2e"`) para que el hook
de pre-commit siga en ~4 segundos. Necesitan un PostgreSQL levantado y las
credenciales que ya usa el proyecto.

## El candado

`conftest.py` crea una base efímera, le corre **las migraciones de verdad** y la
destruye al terminar. Antes de tocar nada verifica dos cosas, y si alguna falla se
niega a seguir:

1. el nombre de la base termina en `_e2e_efimera`;
2. no es la base real del proyecto, aunque el nombre coincidiera.

Un test que borra la base equivocada es un remedio peor que la enfermedad.

## Qué protege cada archivo

| Archivo | Qué protege |
|---|---|
| `test_infraestructura.py` | Que el candado de la base efímera funcione, y que `alembic upgrade head` corra **desde cero**. El primero que se escribió encontró que no corría: el proyecto no se podía reconstruir |
| `test_collector_escribe.py` | Que el collector **escriba de verdad** en cada tabla que dice alimentar. Incluye uno que rompe la config a propósito y exige que el arranque falle a los gritos — sin él, los otros podrían estar pasando por silencio |
| `test_trend_persiste.py` | Que la decisión del día quede guardada, que el candado de frescura frene al bot con velas viejas, y que la contabilidad se reconstruya entera después de un reinicio (la prueba que el carry nunca tuvo) |
| `test_desde_cero.py` | **El extintor descargado**: de una base vacía a que el bot decida, con la contabilidad cerrando. Más idempotencia y que las migraciones bajen y vuelvan a subir |
| `test_muerte_del_proceso.py` | Qué queda cuando al bot lo matan a mitad de algo. La pregunta no es "¿se rompe?" sino **"¿queda mintiendo?"** — y el pico de equity, que antes se perdía y hacía que el freno del drawdown no frenara |
| `test_tablero_llm.py` | Que **cada consulta del tablero** del trader (`grafana/llm`, formato de pestañas v2beta1 desde el 14/11/2026) corra contra la base migrada. Un SQL roto en Grafana no avisa: el panel dice "No data" y se lee como "todavía no hay datos". Y que ningún `ELSE` etiquete a una cartera nueva como "4 · Al azar", que es lo que pasaba al sumar la 5 |
| `test_llm_ciclo.py` | El trader DeepSeek con todo su SQL real (DeepSeek y el mercado, simulados): sin clave no arranca nada y el aviso se anota una vez por día; con clave las carteras arrancan juntas y la 5 vende en corto de verdad (cantidad negativa, efectivo que sube); una cartera que se suma con el experimento en marcha arranca sola en su día 1 y no se fotografía antes; los ETFs se compran **al precio de apertura**; un reinicio reconstruye las carteras idénticas; las predicciones se resuelven; los avisos **no gastan** los intentos del día; y el fin de semana **no repite** predicciones de ETFs. Los dos últimos se corrieron contra el código anterior al arreglo y fallaron, como tenían que fallar |

## Lo que NO cubren

**Binance sigue siendo de mentira**, y es a propósito. Un test que dependa de la red
va a fallar algún día por un límite de pedidos, y entrena a ignorar los rojos —"ah,
es Binance de nuevo"— que es exactamente como se pierde una suite entera. El bug que
estos tests previenen no estaba en Binance: estaba entre el código y la base.
