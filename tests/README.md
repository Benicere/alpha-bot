# tests/ — las estrategias y el motor de simulación

Los tests de la raíz cubren **las dos estrategias con código vivo** —el trader
DeepSeek, que opera en el VPS desde el 02/11/2026, y el trend following sobre
BTC+ETH, archivado ese día y lo único validado para plata real— y el motor de
simulación del que dependen todos los números del proyecto. Los otros tres grupos
tienen su propio README:

- **`tests/health/`** — salud del código operativo. Un fallo = el bot tiene un bug.
- **`tests/stress/`** — validación estadística de las herramientas de análisis.
  Un fallo = una herramienta da resultados engañosos.
- **`tests/e2e/`** — contra un PostgreSQL de verdad, con migraciones reales.
  Un fallo = el código y la base no se entienden. **Excluidos por defecto**.

La cantidad no se escribe a mano (se desactualiza): `.venv/Scripts/python.exe -m pytest --collect-only -q -m "e2e or not e2e"`. Los que no llevan la marca `e2e` corren en segundos y
los dispara solo el hook de pre-commit (`scripts/hooks/pre-commit`, se activa con
`scripts/instalar_hooks.bat`). Los `e2e` quedan afuera del hook a propósito: necesitan
levantar y destruir una base, y un hook que tarda deja de usarse.

```
.venv/Scripts/python.exe -m pytest -q            # todo menos los e2e
.venv/Scripts/python.exe -m pytest -m e2e        # solo los e2e (necesitan PostgreSQL)
.venv/Scripts/python.exe -m pytest tests/ -q     # solo este grupo
```

| Archivo | Qué protege |
|---|---|
| `test_llm_core.py` | La lógica pura del trader DeepSeek, que es además lo pre-registrado: la validación de lo que devuelve el modelo (pesos, probabilidades, nada de apalancamiento), el horario de las 16:30 de Nueva York con su horario de verano (la primera decisión también), el control al azar (reproducible y con la rotación de la cartera 1), las sesiones de Wall Street, el puntaje de Brier, que la consigna diga el capital y los costos verdaderos, y que el Telegram no muestre un capital con un precio faltante |
| `test_llm_cerebro.py` | La conversación con DeepSeek, con la API simulada: que el razonamiento vuelva en cada pedido (si no, la API real contesta 400), que la cartera sin internet no pueda buscar aunque lo intente, que una decisión mal armada vuelva al modelo para que la corrija, los topes de gasto (y que una decisión ya pagada no se tire), y que la clave se relea del `.env` sin reiniciar |
| `test_trend_core.py` | La lógica pura del trend (archivado): que la señal sea la comparación contra la media, que el vol targeting **nunca** apalanque, y que sin historia suficiente no invente un número |
| `test_trend_loop.py` | El camino que mueve plata: comprar cuando la señal se enciende, vender cuando se apaga, **no operar con datos viejos**, que la contabilidad cierre, y que cobre el fee de **spot** y no el de futuros |
| `test_simlab_paridad.py` | Que las cuatro copias del motor de simulación den resultados **idénticos** a la fuente única, y que no haya look-ahead. Es el Mandamiento 13 hecho test |
| `test_llm_apalancado.py` | La cartera 6 (EXP-06, apalancada hasta 3x). **La huella de lo que recibe la 5**, tomada antes de sumar la 6 (y la de la 1 y la 2 otra vez): mismo trato que en `test_llm_cortos.py`, no se actualiza, se revierte. Además: la consigna dice el interés, el margen y cuánto hay que caer para que la liquiden, en números que salen de `core`; con tope 1 los mensajes de error son letra por letra los de siempre; la cuenta del margen (un corto ocupa capital aunque el efectivo sea positivo); el interés por el tiempo que se debió; la baranda de 3x que nunca impide achicar; y la liquidación: cripto ya, ETFs en la apertura, una sola vez |
| `test_llm_cortos.py` | La cartera 5 (EXP-05, con cortos). Lo más importante: **una huella de lo que reciben la 1 y la 2**, tomada antes de sumar la 5; si cambia una coma, falla, porque EXP-04 dejaría de ser lo firmado (no se actualiza la huella: se revierte). Además: que un peso negativo valga solo en la 5, que el límite sea la suma en valor absoluto, la cuenta de un corto (la venta suma al efectivo, el capital baja si el activo sube) y la baranda que no deja un corto más grande que el efectivo |
| `test_resumen_semanal.py` | Que el latido semanal **detecte** los problemas: si el bot dejó de decidir o los datos se atrasaron, el mensaje tiene que decirlo |

## Por qué el de paridad es el más importante

Seis veces en este proyecto una herramienta midió algo distinto de lo que decía
medir, y los tests no detectaron ninguna. `test_simlab_paridad.py` es el
mecanismo que faltaba, escrito como regla en `docs/RULES.md` (Mandamiento 13):
*toda herramienta que simule algo se ata a lo validado con un test*.

Su equivalente para el trend no es un test sino una herramienta:
`tools/analysis/trend_replay.py`, que corre el core real día por día sobre 6 años
contra el backtest que lo validó (2409/2409 señales idénticas al 02/11/2026).
Correrlo ante **cualquier** cambio en `src/trend/`.

El trader DeepSeek no tiene replay posible: un LLM no se backtestea honestamente
(ya leyó el futuro en su entrenamiento). Su ancla es el pre-registro
(`reports/experimentos/04_trader_deepseek.md`), y lo pre-registrado vive en
`src/llm_trader/core.py` con estos tests. Si se toca `consigna.py` sin querer cambiar
el experimento, lo que se verifica es que el texto que ve el modelo quede idéntico.
