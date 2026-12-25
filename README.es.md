# Alpha Bot · por qué descarté una señal que parecía mejorar

[English](README.md) · [Experimentos](reports/experimentos/) · [Incidentes](docs/postmortems/) · [![tests](https://github.com/Benicere/alpha-bot/actions/workflows/tests.yml/badge.svg)](https://github.com/Benicere/alpha-bot/actions/workflows/tests.yml)

En el [experimento 02](reports/experimentos/02_senal_compuesta_oi.md), el factor de beneficio de
un candidato subió de 1,44 a 2,30. Al separar los períodos, encontré solo 50 operaciones en
el segundo tramo, frente a 600 en el primero. También cambió la zona de parámetros que mejor
funcionaba. Eso bastaba para descartar la hipótesis según el criterio del informe.

![Operaciones por período para oi2. Son totales de períodos de distinta duración.](docs/exp-02.svg)

## Qué se puede verificar

El primer commit público es una copia del proyecto privado, con sus [informes](reports/experimentos/).
Las fechas que figuran en ellos son las declaradas por el autor. El historial público
empieza con esa copia y no permite comprobar cuándo se fijaron los criterios de los
experimentos ya cerrados. En el [experimento 04](reports/experimentos/04_trader_deepseek.md),
el informe distingue la fecha del criterio de la firma posterior al inicio.

Para revisar qué cambió desde la publicación, compará los informes con esa copia.
Para contrastar el simulador con el código del bot, corré las [pruebas de paridad](tests/test_simlab_paridad.py)
después de instalar las dependencias.

    git diff $(git rev-list --max-parents=0 HEAD) HEAD -- reports/experimentos/
    python -m pytest tests/test_simlab_paridad.py -q

## Qué sigue en evaluación

El sistema combina recolección de datos, simulación, ejecución y monitoreo. Todas las operaciones
son simuladas. La prueba actual compara las predicciones de DeepSeek con y sin noticias, junto
con controles aleatorios y de compra pasiva. El criterio principal a 180 días es la precisión
de la predicción diaria. Los experimentos 05 y 06 estudian variantes de la cartera.

## Cómo arrancar

    python -m venv .venv && .venv/Scripts/pip install -r requirements.txt
    .venv/Scripts/python -m pytest

Correr el bot necesita PostgreSQL, un `.env` (plantilla en `.env.example`) y las migraciones: ver
[docs/MANUAL.md](docs/MANUAL.md) §2.

## Tests

    .venv/Scripts/python -m pytest          # suite rápida, sin red; corre antes de cada commit
    .venv/Scripts/python -m pytest -m e2e   # contra una base PostgreSQL efímera

Risk management, ejecución, matemática de señales, las estrategias, la paridad entre el bot y su
backtest, y las herramientas operativas. La cantidad es la que diga `pytest --collect-only`.

## Cómo funciona

Cada estrategia vive en su propio módulo (`core.py` puro + loop + portfolio) con sus tablas y su
entry point; `src/main.py` elige la que está habilitada en la config y se niega a arrancar dos. Un
collector mantiene frescos los datos de mercado, un healthcheck horario avisa por Telegram si se
atrasan, y cuatro SLOs (cada umbral sale de un incidente real) se grafican en Grafana. Detalle
completo: [docs/ARCHITECTURE.md](docs/ARCHITECTURE.md).

## Cómo murieron las tesis (el método)

| Qué se probó | Veredicto | Causa de muerte |
|---|---|---|
| Reversión del funding, percentil global | muerto | PF honesto 0,85–1,21 |
| Percentil por par | muerto | el óptimo salta de zona del grid entre períodos |
| Funding + open interest | muerto | la señal se extinguió (600 → 50 trades en 2024–26) |
| Arbitraje de funding entre exchanges | muerto | costos > diferencial (APY −0,15%) |
| Basis trade trimestral | muerto | mediana 5,15%, menos que un plazo fijo |
| Reversión de cascadas de liquidación | muerto | 1,8 trades/mes: sin frecuencia |
| Carry delta-neutral | muerto en la práctica | 54 días en vivo dieron $0,03; el bot operaba 8 monedas donde el backtest validó 36 |
| Trend following + vol targeting (BTC/ETH) | vivo, archivado | backtest 15–25% anual, caída máx. −25%, paridad verificada con replay; 87 días de paper con una sola señal |
| ~1.700 corridas fuera de cripto (5 familias) | 4 muertas, 1 candidata | lo que sobrevive es un reparto de capital (60/40 + el bot), no una estrategia nueva |
| Trader DeepSeek (LLM que lee noticias) | en curso | veredicto el 01/05/2027 por sus predicciones, no por el capital |

## Lo destacado de ingeniería

- **Reglas escritas** ([docs/RULES.md](docs/RULES.md)): un archivo/una responsabilidad, funciones
  puras separadas de la I/O, config fuera del código, y *toda herramienta que simule algo se ata a
  lo validado con un test* (aprendido a la mala, seis veces).
- **Observabilidad nacida de un incidente**: un collector corrió 42 días con 4 de 5 loops muertos
  detrás de un `except` silencioso. La respuesta: chequeos de frescura por tabla, un comando de
  estado en una pantalla, SLOs y [post-mortems](docs/postmortems/) escritos.
- **Chequeos de paridad**: un replay corre el código real del bot sobre 6 años y lo compara señal
  por señal con el backtest.
- **Todo versionado**: migraciones Alembic (un test e2e reconstruye el esquema desde cero), scripts
  de datos idempotentes con dry-run, un hook de pre-commit que frena los commits en rojo.
- **Nada se borró**: conviven cuatro estrategias; cambiar es una línea de config.

## Estructura

| Carpeta | Qué hay |
|---|---|
| `src/` | El bot: `llm_trader/` (la que corre), `trend/`, `carry/`, `loops/` + `signals/` (funding), `collector/`, `execution/` |
| `tools/` | `ops/` (healthcheck, status), `analysis/` (backtests, replay, motor de simulación), `periodic/` (sweep) |
| `tests/` | `health/`, `stress/`, `e2e/` y los tests de las estrategias |
| `migrations/`, `sql/` | Migraciones Alembic y scripts de datos versionados |
| `grafana/`, `docker-compose.yml` | Tableros como código, un Grafana por estrategia |
| `reports/experimentos/` | El expediente de experimentos pre-registrados |
| `Alternativas/`, `afuera/`, `patio_de_recreo/` | Registros de exploración (históricos, no se tocan) |
| `docs/` | Arquitectura, manual, reglas, hoja de ruta, decisiones, post-mortems, el estudio completo (`.tex`) |

## Documentación

| Doc | Responde |
|---|---|
| [docs/ARCHITECTURE.md](docs/ARCHITECTURE.md) | ¿Cómo está armado, qué hace cada pieza? |
| [docs/MANUAL.md](docs/MANUAL.md) | ¿Cómo lo instalo, despliego, recupero, arreglo? |
| [docs/RULES.md](docs/RULES.md) | ¿Qué reglas del proyecto no se rompen nunca? |
| [docs/ROADMAP.md](docs/ROADMAP.md) | ¿Qué corre hoy, qué sigue, qué se hizo? |
| [docs/decisions/](docs/decisions/) | ¿Por qué se eligió esto y qué lo reabriría? |
| [docs/postmortems/](docs/postmortems/) | ¿Qué se rompió, cuánto costó, qué lo previene? |
| [docs/guia_alpha_bot.tex](docs/guia_alpha_bot.tex) | La historia completa, escrita como estudio |

## Lo que aprendí

Hay cuatro fuentes de retorno sostenible: un servicio prestado, una ventaja estructural, una prima
por un riesgo que otros no quieren tomar, y el trabajo. Un retorno prometido que no puede decir de
cuál sale es supervivencia estadística o estafa. Y un test escrito con el mismo supuesto que el
autor pasa en verde: ninguno de los incidentes documentados lo encontró un test; se encontraron
ejecutando lo que se asumía que andaba y comparando contra una fuente externa.

## Licencia

MIT. Ver [LICENSE](LICENSE).
