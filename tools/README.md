# tools/

Scripts ejecutables del proyecto, agrupados por intención de uso.

Todos se corren **desde la raíz del proyecto** (no desde tools/), porque los imports
`from src.x import y` esperan ese cwd.

## reino/ — El chat de la maqueta 3D

Preguntas sobre el proyecto, contestadas por DeepSeek. Corre solo en la PC y no toca al bot.
Se abre con doble clic en `scripts/abrir_reino.bat`. Detalle en CLAUDE.md, "El chat de la maqueta".

| Archivo | Qué hace |
|---|---|
| `reino/corpus.py` | Qué puede leer DeepSeek, limpio de secretos, y el buscador. **Todo lo que sale de la PC pasa por acá.** |
| `reino/guion.py` | La animación que devuelve: vocabulario cerrado y su validación. Lógica pura. |
| `reino/consejero.py` | La conversación con DeepSeek. Usa el mismo `Cerebro` que el bot. |
| `reino/servidor.py` | Servidor local en 127.0.0.1: guarda la clave, sirve la página, tope mensual y piso de saldo. |

## analysis/ — Para entender qué pasa

### La que importa hoy

| Script | Qué hace |
|---|---|
| `analysis/trend_replay.py` | **La herramienta más importante del proyecto.** Corre el core REAL del bot (`src/trend/core.py`) día por día sobre 6 años y verifica que reproduce el backtest que aprobó la estrategia. Si no da paridad, el bot dejó de ser lo validado. |
| `analysis/simlab.py` | **El motor de simulación, y hay UNO solo.** Simula carteras con costos por activo, vol targeting, impacto de mercado y costo de shortear. Reemplazó cuatro copias que sumaban ~740 líneas repetidas — cuatro copias son cuatro oportunidades de divergir en silencio, que es el bug que apareció seis veces. `tests/test_simlab_paridad.py` verifica que siga dando idéntico a lo validado. |

```bash
# SIEMPRE backfillear primero: el replay lee la DB LOCAL, que se congela
.venv/Scripts/python.exe -m src.collector.main --backfill
.venv/Scripts/python.exe -m tools.analysis.trend_replay
```

> **Por qué el backfill primero.** El replay lee la base local, que solo se
> actualiza cuando alguien corre el collector a mano. El 02/09/2026 se lo
> encontró dando "PARIDAD OK" sobre datos congelados 26 días antes, sin cubrir
> ninguno de los días que el bot llevaba operando, y afirmando en su bloque
> "ESTADO HOY" que el bot debía estar afuera del mercado cuando llevaba dos
> semanas comprado. Desde entonces avisa cuando los datos están viejos y acota
> el veredicto a la fecha que realmente cubre — pero el aviso no reemplaza al
> backfill. **Correlo cada vez que toques un parámetro de `src/trend/core.py`**
> (ver docs/RULES.md > Excepciones vigentes > E1).

### De la estrategia de funding (histórica, murió en junio de 2026)

| Script | Qué hace |
|---|---|
| `analysis/backtest_single.py` | Corre UN backtest con la configuración del archivo. Para evaluar una config puntual. |
| `analysis/backtest_compare_variants.py` | Corre 3 variantes (baseline, tight SL, strict percentiles) y las compara lado a lado. |
| `analysis/pair_ranking.py` | Calcula score por par (bull_PF vs bear_PF) usando BTC SMA-200 como clasificador de régimen. Salida: `reports/pair_ranking.csv`. |
| `analysis/percentile_compare.py` | Compara distribuciones de percentiles de funding rate entre pares. |
| `analysis/report.py` | Reporte de performance del paper trading (PF, edge, win rate, drawdown). **Sus criterios de go-live no aplican al trend**: hablan de trades cerrados y Profit Factor, conceptos de una estrategia de entradas y salidas discretas. |
| `analysis/monte_carlo.py` | Stress test del sizing. `--mode block` (default) samplea ventanas contiguas y modela concurrencia; `--mode trade` es el viejo, cota optimista. |
| `analysis/golive_criteria.py` | Deriva los umbrales de go-live de los datos en vez de números mágicos (mínimo n para PF>1.3 con falso positivo ≤5%, piso de edge = P95 del ruido). |
| `analysis/carry_prototype.py` | Prototipo del carry delta-neutral (EXP-03). El carry corrió 54 días en paper y quedó archivado — ver ROADMAP "Veredicto del carry". |

```bash
.venv/Scripts/python.exe tools/analysis/backtest_single.py
.venv/Scripts/python.exe tools/analysis/monte_carlo.py --mode block
```

## periodic/ — Para correr cada 2-3 meses

| Script | Qué hace |
|---|---|
| `periodic/sweep.py` | Sweep de parámetros con walk-forward estricto. Grid POR DIRECCIÓN en `config/sweep_grid.yaml` (long_only / short_only / both); flag `--direction` para correr una sola. Universo de `config/pairs.yaml > approved`. Salida: CSV con fecha en `reports/sweeps/` + tabla `sweep_results` (con columna `direction`). |
| `periodic/discovery.py` | Descubre candidatos nuevos para la whitelist: top N de Binance por volumen → filtros de calidad → backfill → pair ranking con la config del ÚLTIMO sweep (lookback y long_only incluidos). Imprime bloque listo para pegar en `config/pairs.yaml`. |

```bash
.venv/Scripts/python.exe -m tools.periodic.sweep --strict-walk-forward                # todas las direcciones
.venv/Scripts/python.exe -m tools.periodic.sweep --strict-walk-forward --direction long_only
.venv/Scripts/python.exe -m tools.periodic.sweep --strict-walk-forward --date-from 2023-01-01   # split temporal
.venv/Scripts/python.exe -m tools.periodic.discovery --count 50
```

**Flujo trimestral completo** (en este orden): 1) re-derivar universo por mérito
(filtros de `collector/pairs.fetch_top_pairs` → editar `pairs.yaml > approved`),
2) datos: `backfill_extended --candles-only` + script de reparación de funding
(`migrations/data/2026_06_10_repair_funding_predicted_rows.py --pairs approved`),
3) sweep (agregado + splits), 4) `monte_carlo` + `golive_criteria`, 5) `pair_ranking`
+ `discovery` → whitelist, 6) actualizar configs y deploy.

## ops/ — Operación manual

| Script | Qué hace |
|---|---|
| `ops/manual_trade.py` | Operar/cerrar posiciones a mano sin tocar el bot, ver status, descongelar pares. |
| `ops/backfill_extended.py` | Backfill histórico de velas desde data.binance.vision. Lee pares de `config/pairs.yaml` (`--from-config approved`). Para FUNDING usar el script de reparación (settled + timestamps redondeados): `--candles-only` es el modo recomendado. OJO: el archive mensual no incluye el mes en curso — completar el gap con `src.collector.candles.backfill_candles` (ccxt). |
| `ops/healthcheck.py` | Cron horario del VPS: freshness + spot-check de funding contra la API oficial + proceso + errores. Incluye `check_trend_deciding` (¿el trend sigue tomando su decisión diaria?) cuando `trend.enabled` está activo. |
| `ops/status.py` | Estado consolidado del bot en una pantalla. **Una sección por estrategia**, elegida por config: muestra la que corre y no se cae si las tablas de una archivada ya no existen. |
| `ops/verificar_backup.py` | **Prueba que un backup SIRVA**, restaurándolo de verdad en una base temporal y verificando que tenga las tablas del bot y datos adentro. Un backup sin restauración probada no es un backup: es un archivo grande que da tranquilidad falsa. Devuelve 0/1, así que sirve para un cron. |
| `ops/resumen_semanal.py` | **El latido de los domingos.** Cron del VPS (domingos 12:00 UTC): manda por Telegram capital, resultado de la semana, estado, órdenes y salud. Es un *dead man switch*: con la señal apagada el bot puede pasar semanas sin operar, así que el silencio es ambiguo — **si el domingo no llega el mensaje, algo se rompió**. |
| `ops/backfill_oi_metrics.py` | Backfill de interés abierto histórico desde Binance Vision (se usó para EXP-02). |

```bash
.venv/Scripts/python.exe tools/ops/manual_trade.py status
.venv/Scripts/python.exe tools/ops/manual_trade.py unfreeze BTC/USDT:USDT
```

## ml/ — Modelo de scoring (deshabilitado en Fase 4)

| Script | Qué hace |
|---|---|
| `ml/train.py` | Entrena el LightGBM scorer con trades históricos. |

## Reglas de oro

- **Nunca** dejes un script ejecutable suelto en la raíz del proyecto.
- Si tu script necesita una constante (lista de pares, threshold), **leela de `config/`** — no la hardcodees acá.
- Si un script duplica lógica con otro, refactorá: la lógica común va a `src/`, los scripts solo orquestan.
