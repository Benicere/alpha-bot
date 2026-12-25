# tests/stress/ — Stress / validación estadística

Tests que verifican que la **validación estadística de la estrategia es metodológicamente
correcta**. No prueban que el bot opere bien — prueban que las herramientas que usamos
para *decidir si la estrategia tiene edge* no nos mienten.

La diferencia con `health/`: un fallo acá no significa que el bot tenga un bug operativo,
significa que **una herramienta de análisis está dando resultados engañosos** (look-ahead
bias, Monte Carlo mal calculado), lo cual es peor porque corrompe decisiones de plata real.

Correr solo este grupo:

```
.venv/Scripts/python.exe -m pytest tests/stress -q
```

La cantidad no se escribe a mano (se desactualiza): `.venv/Scripts/python.exe -m pytest --collect-only -q tests/stress`.

| Archivo | Qué protege |
|---|---|
| `test_sweep_strict_walkforward.py` | Que el sweep estricto NO tenga look-ahead bias: las señales del fold N tienen timestamps DENTRO del test window del fold N |
| `test_monte_carlo.py` | Las 4 funciones puras del Monte Carlo + Risk of Ruin (equity curves, percentiles, ruina) |
| `test_engine_sl_semantics.py` | La paridad backtest vs bot vivo en el SL durante el `min_hold`. Es el test que blinda el primero de los seis bugs del proyecto: el backtest desactivaba el stop loss y el bot vivo no |
| `test_sweep_directions.py` | El sweep direccional: `short_only` en el generador de señales y el formato por-dirección del grid |
| `test_perpair_percentiles.py` | El modo percentil por par (EXP-01) |
| `test_oi_filter.py` | El filtro de confirmación por open interest (EXP-02) |

## Nota sobre los stress tests de configuración

Los stress tests de una **configuración concreta** (Monte Carlo sobre la config ganadora,
pair ranking por par) NO viven acá — se corren on-demand con las herramientas de
`tools/analysis/` (`monte_carlo.py`, `pair_ranking.py`). Esta carpeta solo tiene los tests
automáticos que validan que esas herramientas estén bien hechas.
