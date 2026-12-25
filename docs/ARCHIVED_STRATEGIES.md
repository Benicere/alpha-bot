# Estrategias archivadas — cómo era el bot de funding

> **Para:** quien mantiene + IA · **Clase:** HISTÓRICO · **Movido acá:** 03/12/2026
> **Responde:** ¿qué estrategia operaba el bot antes del trader DeepSeek, con qué parámetros, y
> cómo estaba armado?
>
> Todo esto estaba en `CLAUDE.md` y en el README operativo. Se movió sin reescribir: los números
> y "hoy" son los de la fecha de cada sección. La estrategia de funding murió en junio de 2026
> (ver `docs/ROADMAP.md` > Estados anteriores); el código sigue en `src/loops/`, apagado.
> Nombres viejos que aparecen en este texto: `ARCHITECTURE.md` = [`docs/RULES.md`](RULES.md); `README.md` (el operativo) = [`docs/MANUAL.md`](MANUAL.md); `ROADMAP.md` = [`docs/ROADMAP.md`](ROADMAP.md); `README_SHOWCASE.md` = `README.md`; `docs/LEVANTAR_TODO.md` = `docs/MANUAL.md` §1.

## Índice
- [Qué era Alpha Bot](#qué-era-alpha-bot-la-estrategia-de-funding)
- [Parámetros, pares y collector](#parámetros-óptimos-sweep-estricto-walk-forward-del-28052026)
- [Qué vigilar en paper y re-validación trimestral](#qué-vigilar-en-paper-trading)
- [Features implementados (historial)](#features-implementados-historial-completo)
- [Criterios para pasar a live](#criterios-para-pasar-a-live)
- [Performance esperada (del README operativo)](#performance-esperada-de-la-estrategia-de-funding)
- [Reflexión sobre arquitectura y diseño (27/05/2026)](#reflexión-sobre-arquitectura-y-diseño-27052026)

## Qué era Alpha Bot (la estrategia de funding)

Bot de trading automatizado para Binance Futures Perpetuos (USDT-M).
Explota **funding rate mean reversion**: cuando demasiados traders están apalancados en una dirección, el funding rate se distorsiona y la reversión genera ganancia.

NO es un bot de indicadores técnicos (RSI, MACD). NO usa ML actualmente (deshabilitado).
La señal viene de una mecánica real del mercado, no de pattern matching.

## Parámetros Óptimos (Sweep estricto walk-forward del 28/05/2026)

Resultado del sweep estricto walk-forward (sin look-ahead bias) sobre ~6 años de datos (2020-2026):

- **8.820 combinaciones** evaluadas (grid expandido)
- **70 folds** de walk-forward estricto (90 días train, 30 días test, 30 días step)
- En cada fold, los percentiles P_long/P_short se calculan **solo con datos hasta `train_end`** (sin contaminación del futuro)
- Solo pares del universo aprobado (19 pares con 3+ años de historia en Binance y >$20M volumen)

### Mejor configuración
```
percentile_long: 15      # Funding below P15 → LONG
percentile_short: 75     # Funding above P75 → SHORT  (cambió de 97 → 75)
stop_loss_pct: 1.5%      # Corta pérdidas rápido
take_profit_pct: 8.0%    # Deja correr ganancias
max_hold_hours: 24       # Máximo 24h con posición abierta
min_hold_hours: 8        # No cierra antes de 8h (evita ruido)
```

**PF promedio: 1.48 | Consistency: 83% de folds rentables | Win rate por trade: ~37%**

Las métricas del sweep estricto:

| Métrica | Valor |
|---|---|
| Trades por fold (promedio) | ~61 |
| Trades totales (todos los folds) | 4274 |
| PnL promedio por trade (stake fijo $200) | $0.89 |
| Edge por trade | 0.445% |
| Profit Factor promedio | 1.484 (rango 0.42 - 3.66, std 0.61) |
| Win rate por trade | 37% |
| Max DD promedio mensual | 4.23% |
| Max DD peor fold | 14.74% |
| Consistency (folds con PF > 1.0) | 83% (~10 de 12 meses rentables) |

**El óptimo cambió respecto al sweep viejo (P15/P97 PF=1.65 del 15/04/2026)**: P_short pasó de 97 (muy extremo) a 75 (más permisivo). Eso implica **muchísimos más SHORTs en producción** que con la config anterior. El PF bajó 10% (1.65 → 1.48) — es lo esperable cuando se quita el look-ahead bias.

### Por qué se descartó el sweep viejo
El sweep del 15/04 calculaba los percentiles globales (P15/P97) sobre **todos los 6 años de datos**, incluyendo los datos del futuro relativo a cada fold de test. Eso es look-ahead bias: las decisiones del "examen" tenían información que en vivo no se podría tener. El PF=1.65 estaba inflado. El sweep estricto del 28/05 corrige esto recalculando percentiles dentro de cada fold, solo con datos hasta `train_end`.

Más detalle en `docs/guia_alpha_bot.tex` sección "El sweep tenía look-ahead bias y se corrigió" (label `sec:walk-forward-corregido`).

### Distinción importante: consistency vs win rate

- **Consistency 83%**: el 83% de los *folds* de walk-forward fueron rentables (período de 30 días con PF > 1.0). Eso se traduce a **~10 meses buenos de cada 12**.
- **Win rate 37%**: el 37% de los *trades individuales* termina en ganancia.
- Estos son conceptos distintos. No confundir. El win rate bajo es intencional: la estrategia gana porque las ganadoras (TP=8%) son mucho más grandes que las perdedoras (SL=1.5%).

### Estimación de retorno mensual

| Escenario | Valor |
|---|---|
| Backtest puro (stake fijo $200 / balance $1000) | +5.4% / mes |
| Producción con sizing dinámico (~50% del cash en promedio) | +8% a +13% / mes (estimación lineal scalada por 2.5x con risk limits) |

El backtest usa stake fijo de $200 (20% del balance). En producción el sizing es dinámico: 50% del cash si no hay posiciones, 100% del cash restante si ya hay 1 abierta. Eso amplifica el efecto ~2.5x respecto al backtest, pero con compounding y risk limits el rango realista es entre +8% y +13% mensual.

### Warning
PF std alta (0.61) → alta varianza entre meses. Hay meses donde pierde. Eso es normal con este tipo de estrategia asimétrica (pocas ganadoras grandes, muchas perdedoras chicas). Un mes "perdedor" no es catástrofe: el peor mes histórico del backtest fue -14.74% y el threshold del circuit breaker está en -18%.

## Pares Validados — Whitelist Actual (15/04/2026)

Resultado del pair ranking con P15/P97, validación bull+bear (BTC SMA-200), universo de 19 pares aprobados.
Solo pasan pares rentables en AMBOS regímenes con mínimo 10 trades cada uno y PF > 1.3.

| Par | Score | Bull_PF | Bear_PF | Confianza |
|-----|-------|---------|---------|-----------|
| BTC/USDT:USDT | 0.80 | 1.32 | 2.48 | ALTA |
| TRX/USDT:USDT | 0.77 | 1.49 | 1.72 | ALTA |
| CRV/USDT:USDT | 0.73 | 2.21 | 2.00 | ALTA |
| AAVE/USDT:USDT | 0.70 | 2.52 | 1.63 | ALTA |
| XRP/USDT:USDT | 0.70 | 1.44 | 2.01 | ALTA |
| DOGE/USDT:USDT | 0.66 | 1.39 | 2.13 | ALTA |
| LTC/USDT:USDT | 0.62 | 1.56 | 2.06 | ALTA |
| ETH/USDT:USDT | 0.62 | 1.38 | 1.94 | ALTA |

Pares descartados o eliminados del anterior whitelist: ARIA (colapso -80%, blacklist permanente), SIREN (pump-and-dump confirmado, blacklist), RIVER (whale manipulation confirmada, blacklist), BULLA/4/RUNE/SUSHI/DYDX/MANA (no pasaron el pair ranking con los nuevos percentiles P15/P97).

## Filosofía del Collector: Whitelist-Only (implementado 15/04/2026)

**El collector NO descubre pares. Solo recolecta datos para la whitelist.**

El enfoque anterior (filtrar el top-30 por volumen, aprobar los "buenos") era fundamentalmente incorrecto: el universo de Binance crece con pairs manipulados/tokenizados nuevos continuamente. Ningún filtro automático puede anticiparlos todos.

Solución: **invertir la lógica**.
- El collector toma la whitelist de `config/pairs.yaml` y recolecta datos solo para esos pares.
- La whitelist se actualiza **manualmente** cada 2-3 meses usando `tools/periodic/discovery.py`.

### Filtros de calidad para que un par entre a la whitelist

Para que un par sea *candidato* a la whitelist debe pasar todos:

1. **No es activo no-crypto**: excluye XAU/XAG/EUR/GBP/JPY (forex y commodities tokenizados), TSLA/AAPL/NVDA (stocks tokenizados), PAXG/CRCL (gold-backed tokens, Circle NYSE)
2. **No está en PERMANENT_BLACKLIST**: ARIA, SIREN, RIVER — confirmados manipulados, jamás vuelven
3. **Mínimo 3 años de historia de funding rate en Binance**: verificado vía `fetch_funding_rate_history(since=Sep2019, limit=1)`. Si el registro más antiguo en Binance es de hace menos de 3 años, el par no tiene suficientes datos históricos para el backtest
4. **Volumen ≥ $20M en 24h**: Binance Futures, no market cap
5. **Rentable en BULL y BEAR**: validado con pair ranking (BTC SMA-200 como clasificador de régimen)

El filtro del punto 3 es el más importante: **son 3 años de historia en Binance, no en nuestra DB**. Se consulta directamente la API de Binance (no el conteo de rows local).

### Por qué 3 años y no 6

- 6 años: excluye muchos pares válidos que nacieron en 2021-2022 (DeFi boom). Muy restrictivo.
- 3 años: suficiente para cubrir al menos un ciclo bull completo + bear completo. Balance correcto.

## Proceso de Actualización Trimestral (tools/periodic/discovery.py)

Cada 2-3 meses, cuando querés actualizar la whitelist:

```bash
# Descubrir candidatos nuevos (top 30 por volumen de Binance)
.venv/Scripts/python.exe -m tools.periodic.discovery             # top 30
.venv/Scripts/python.exe -m tools.periodic.discovery --count 50  # top 50
```

El script:
1. Fetcha top N pares por volumen de Binance Futures
2. Aplica todos los filtros de calidad (NON_CRYPTO, BLACKLIST, 3yr history, $20M vol)
3. Backfilla datos históricos solo para los pares nuevos (no duplica los que ya están en DB)
4. Corre pair ranking (bull+bear) con la mejor config del sweep más reciente
5. Imprime tabla con scores y un bloque listo para pegar en `config/pairs.yaml`

Después revisás el output manualmente, decidís qué pares agregar/sacar de la whitelist, editás `config/pairs.yaml` y subís al VPS.

**Para que discovery funcione, primero debe haberse corrido el sweep** (`tools/periodic/sweep.py` — necesita `sweep_results` en DB).

## Qué Vigilar en Paper Trading

1. **PF real vs backtest**: si después de 30+ trades el PF está muy por debajo de 1.3, algo no funciona igual en live.
2. **Win rate ~37%**: es esperado. El bot pierde más veces de las que gana. Las ganadoras son más grandes. No asustarse por rachas de 3-5 pérdidas seguidas.
3. **Drawdown**: el backtest mostró max DD de 17.2%. Si en paper supera 18%, revisar (threshold del circuit breaker total es 18%).
4. **Pares que no generan señales**: con P15/P97 las señales son más raras (percentiles más extremos). Puede pasar 1-2 días sin trades. Es normal con esta configuración.

## Re-validación Trimestral

Cada 2-3 meses correr:
```bash
# 1. Actualizar datos locales
.venv/Scripts/python.exe -m src.collector.main --backfill

# 2. Sweep de parámetros (lee la DB local, universo desde config/pairs.yaml > approved)
#    Escribe resultados en sweep_results (DB + CSV) y actualiza config/sweep_best.yaml
.venv/Scripts/python.exe -m tools.periodic.sweep

# 3. Descubrir candidatos nuevos para la whitelist
.venv/Scripts/python.exe -m tools.periodic.discovery --count 50

# 4. Si cambian parámetros o whitelist, subir los configs al VPS
scp config/*.yaml $VPS:$VPS_DIR/config/
ssh $VPS "sudo systemctl restart alpha-bot"
```

Si los parámetros óptimos cambiaron drásticamente, `config/sweep_best.yaml` se actualiza solo.
Si siguen parecidos (SL bajo, TP alto, percentiles extremos), la estrategia sigue vigente.

### Cómo se guardan los resultados de cada sweep

- **DB `sweep_results`**: acumulativa. Cada corrida hace INSERT con `run_time` del momento. Nunca borra. Para filtrar una corrida específica: `WHERE run_time::date = '2026-06-02'`.
- **CSV `reports/sweeps/sweep_results_YYYYMMDD.csv`**: un archivo por corrida con fecha en el nombre. No se sobreescribe. Los CSV viejos con fees incorrectos están en `reports/archive/`. Estructura de `reports/`: `sweeps/` (CSVs vigentes), `pair_ranking/`, `archive/` (CSVs y logs superados), más `sweep_summary.md` y `split_comparison.md` en la raíz.
- **`reports/sweep_summary.md`**: registro narrativo de cada sweep. Documenta motivo, grid usado, ganador elegido, fees usados y estado. **Actualizar manualmente después de cada sweep** con el ganador y las métricas finales.
- **`config/sweep_best.yaml`**: autogenerado por el sweep con la mejor configuración. Es lo que lee el bot en producción. NO editar a mano.

**Regla**: cuando termina un sweep, completar la entrada en `sweep_summary.md` con el ganador elegido y las métricas. Eso es lo que permite comparar sweeps entre sí en sesiones futuras.


## Features implementados (historial completo)

> Las decisiones de esta época están en [`decisions/`](decisions/) (0001-0007), y la validación
> del umbral de freeze en [0003](decisions/0003-freeze-a-los-5-sl.md).

1. **Filtro de liquidez (11/04/2026)**: antes de abrir un trade, se verifica que el par tenga >$20M de volumen en futuros en las últimas 24h. Se usa volumen de futuros (no market cap) porque es lo que mide la profundidad real del order book.

2. **Priorización por strength (11/04/2026)**: cuando hay múltiples señales, se abren primero las de mayor strength (mayor distorsión de funding = mayor edge esperado).

3. **Position sizing dinámico (11/04/2026)**: con 0 posiciones abiertas se usa 50% del cash. Con 1 posición, se usa 100% del cash restante. El cash se resta al abrir un trade y se devuelve (stake + PnL) al cerrar. Al iniciar, el portfolio **siempre reconstruye el cash desde la DB** (initial_balance + sum(PnL cerrados) - stakes abiertos) — no depende de snapshots que pueden ser stale.

4. **Graceful shutdown (11/04/2026)**: crear archivo `STOP` en la raíz del proyecto. El bot deja de abrir nuevas posiciones y espera a que las abiertas se cierren por SL/TP/time. Cuando no queda ninguna abierta, se apaga limpiamente. Notifica por Telegram.

5. **Paper = Live (11/04/2026)**: en paper trading, el executor abre una conexión read-only a Binance (`_price_exchange`) para obtener precios idénticos a los que usaría en live. No se usan precios de DB/candles para decisiones de exit.

6. **Signal rankings (14/04/2026)**: el signal loop guarda un snapshot de las monedas de la whitelist en la tabla `signal_rankings` cada hora. Incluye: cumulative funding, percentil global, dirección, strength, si tiene señal activa, si tiene posición abierta. Grafana muestra este ranking en el panel "Signal Ranking — Competencia por Slots". **Nota**: el campo `has_position` puede estar stale hasta 1h (se graba en el signal loop). El panel de Grafana hace JOIN directo con la tabla `trades` para mostrar el estado real.

7. **Whitelist-only collector (15/04/2026)**: el collector ya no busca/filtra top-30. Solo sirve la whitelist de `config/pairs.yaml`. Eliminada la función `fetch_top_pairs()` del flujo normal. La discovery pasó a `tools/periodic/discovery.py` (proceso manual trimestral). El check de historia mínima consulta Binance directamente (`fetch_funding_rate_history(since=binance_launch_ms, limit=1)`), no la DB local.

8. **Resumen diario por Telegram (14/04/2026)**: el exit loop detecta cambio de día (medianoche UTC) y envía automáticamente: equity, PnL del día, trades con W/L y win rate, Profit Factor del día, posiciones abiertas, drawdown. Máximo 2 minutos de demora.

9. **Circuit breaker persistente en DB (14/04/2026)**: el estado del circuit breaker se guarda en la tabla `circuit_breaker_state`. Al reiniciar el bot, carga el estado y lo restaura si sigue vigente. Para resetear manualmente: `DELETE FROM circuit_breaker_state` desde psql en el VPS.

10. **Circuit breaker threshold 3% → 8% daily (14/04/2026)**: el 3% era demasiado conservador para mean reversion. El 8% solo frena días verdaderamente catastróficos.

11. **MaxDD total 15% → 18% (15/04/2026)**: backtest mostró MaxDD=17.2%. El threshold de 15% hubiera disparado circuit breaker en operación normal. Elevado a 18%.

12. **Pair freeze con modo observación (14/04/2026, ajustado)**: si un par acumula **5 SL consecutivos** sin ningún rebote (TP o time), se freezea automáticamente. Durante el freeze, cada ciclo del signal loop evalúa: precio (recuperó ≥10% del mínimo), funding (volvió a zona neutral P15-P85), volumen (≥$20M). Si los tres se normalizan después de 24h mínimo → se descongela y notifica por Telegram. Si después de 48h sigue mal → alerta manual. Estado persiste en tabla `frozen_pairs`. Para descongelar manualmente: `.venv/Scripts/python.exe -m tools.ops.manual_trade unfreeze SYMBOL/USDT:USDT`. **El threshold 5 está validado cuantitativamente, ver sección "Validación cuantitativa del threshold de freeze" más abajo.**

13. **Manual Trade Tool — `tools/ops/manual_trade.py` (14/04/2026)**: script independiente para operar sin detener el bot. Comandos:
    - `open SYMBOL LONG|SHORT STAKE [--sl %] [--tp %]` — abre posición manual con SL/TP del config por defecto o custom
    - `close SYMBOL` — cierra posición y registra PnL
    - `status` — muestra equity, posiciones abiertas, pares freezeados y estado del circuit breaker
    - `unfreeze SYMBOL` — descongela un par manualmente

14. **Sensores de contexto de mercado A/B/C (16/05/2026)**: tres sensores informativos (NO actuadores) que mandan Telegram cuando detectan condiciones de "lluvia macro". Viven en `src/sensors/`:
    - **A — `macro_detector.py`**: calcula promedio del percentil global de funding de la whitelist en cada signal cycle (1h). Si avg < 25 (mercado cargado para LONG) o > 75 (mercado cargado para SHORT) → alerta. Cooldown 12h. Cambio a/desde neutral siempre alerta.
    - **B — `macro_calendar.py`**: lee el RSS de ForexFactory cada 6h. Si hay evento US high-impact (PPI/CPI/FOMC/NFP) en próximas 24h → alerta. No duplica eventos.
    - **C — `btc_regime.py`**: una vez cada 24h calcula BTC vs SMA-200. Si hay cruce (bull→bear o bear→bull) → alerta. Primer chequeo silencioso para inicializar estado.

    Los tres se inicializan en `main.py` (dict `sensors`), se pasan al signal_loop, y se invocan al final de cada `signal_cycle` después de la observación de freezeados. Estado en memoria (no DB) — al reiniciar el bot pueden mandar 1 alerta repetida, es aceptable. Notificadores en `telegram.py`: `notify_macro_skew`, `notify_btc_regime_change`, `notify_macro_event`.

    **Importante para futuras sesiones**: son sensores, NO modifican comportamiento del bot. La estrategia sigue siendo la del sweep. Su propósito es psicológico/operativo — que el dueño no entre en pánico durante rachas malas que son macro y no bug. Si en una sesión futura se propone "que el bot pause cuando A se dispara", eso sería convertir sensor en actuador y requiere backtest validado primero — NO es decisión trivial.

15. **Fase 1 de observabilidad operativa (27/05/2026)**: implementada como respuesta al incidente del collector zombie. Cuatro herramientas nuevas para detectar problemas antes de que escalen 42 días sin que nadie se entere:

    - **`tools/ops/healthcheck.py`**: chequea freshness de tablas (`funding_rates`, `open_interest`, `candles`), estado de systemd, errores recientes en logs. Si encuentra problema, alerta por Telegram con cooldown de 12h (vía tabla `healthcheck_alerts`). Corre por cron horario en el VPS: `0 * * * * cd $VPS_DIR && .venv/bin/python -m tools.ops.healthcheck`. Usá `--report` para imprimir sin alertar. **El umbral de freshness está en `TABLE_FRESHNESS_THRESHOLDS` del script** (funding_rates: 12h, open_interest: 30min, candles: **3h desde el 09/09/2026** — estaba en 2h y el peor gap real medido en produccion fue de 1,93h, o sea a cuatro minutos de la primera falsa alarma; ver `docs/slos.md`). Mira `created_at` (no `timestamp`) porque los funding rates de Binance se publican con timestamp del próximo cierre futuro.

    - **`tools/ops/status.py`**: imprime estado consolidado del bot en una pantalla (systemd, freshness por tabla, equity/cash/DD, posiciones abiertas, frozen pairs, último signal cycle, alertas de healthcheck). Reemplaza el ritual previo de mirar 5 lugares distintos para entender qué está haciendo el bot. Usá `--json` para output programático.

    - **Tests en `tests/health/test_collector_startup.py`**: 4 tests que verifican (a) que el código del collector compile sin nombres no definidos, (b) que `run_collector` tenga la línea `data_cfg = cfg["data"]` (chequeo estático del bug del 15/04), (c) que el `except` del setup loggee con `exc_info=True`, (d) que el setup completo no levante excepciones cuando se ejecuta con dependencias mockeadas. Estos 4 tests habrían detectado el collector zombie en CI antes del deploy.

    - **Audit de `try/except Exception:`**: se convirtieron 5 `except: pass` silenciosos en `log.warning/debug` con mensaje. Archivos tocados: `src/loops/exit_loop.py` (3 lugares: notify_pair_frozen, notify_bot_stopped, notify_circuit_breaker), `src/sensors/macro_calendar.py` (parse de RSS items), `src/execution/risk/frozen_pairs.py` (chequeo de volumen). El propósito: cualquier futuro bug silencioso ahora deja huella en logs.

    **Migración asociada**: `migrations/versions/c2d3e4f5a6b7_healthcheck_alerts.py` crea la tabla `healthcheck_alerts` que persiste el cooldown entre ejecuciones del cron.

    **Lo que NO hace Fase 1**: no introduce nuevas dependencias, no toca código del bot principal (excepto los `except: pass` ya mencionados), no requiere reinicio del bot para tomar efecto del healthcheck/status (corren standalone).

    **Pendientes documentados en [ROADMAP.md](ROADMAP.md)**: post-mortems formales (Fase 3.3). Las Fases 3.1 (metricas) y 3.2 (SLOs) se hicieron el 09/09/2026 — ver "Observabilidad: los cuatro SLOs" mas abajo. El sweep walk-forward y todo lo de la estrategia de funding quedaron sin efecto: esa estrategia esta muerta.

16. **Fase 2 de observabilidad: logs estructurados JSON (27/05/2026)**: `src/utils/logging.py` ahora soporta dos formatos elegibles desde config:
    - **`format: text`** (default, retrocompatible): formato legible `2026-05-27 09:00 | INFO | alpha_bot.collector | mensaje`.
    - **`format: json`**: una línea JSON por log con campos `ts` (UTC ISO), `level`, `logger`, `message`, `exception` (si hay) y todos los `extra={...}` que se pasen al log call.

    **API del logger NO cambió**: cualquier `log.info("msg", extra={"symbol": "BTC"})` sigue funcionando. La diferencia es solo el formato del output. Para activar JSON: editar `config/user.yaml > logging.format: json` y reiniciar el bot.

    **Para qué sirve**: con logs JSON podés hacer queries con `jq`: `jq 'select(.level=="ERROR")' logs/alpha_bot.log`, filtrar por symbol/component/error type. También deja preparada la infra para Loki en Fase 3 (centralizar logs).

    **Tests**: `tests/health/test_logging_format.py` cubre formatter standalone, serialización de excepciones, fields extra, idempotencia, formato inválido. Total suite: 69 tests pasan.

    **Pendiente Fase 2.1 (opcional)**: agregar `extra={"component": ..., "symbol": ...}` en logs clave del signal_loop, exit_loop, collector. Sin esto los logs JSON son útiles pero hay que parsear el `message` para filtrar por símbolo. Decisión de cuándo hacerlo: cuando se necesite (no urgente).

17. **Modo strict walk-forward en el sweep (27/05/2026)**: `tools/periodic/sweep.py` ahora soporta flag `--strict-walk-forward`. Diferencia con el modo viejo:

    - **Modo standard (default, sin flag)**: en cada fold de walk-forward, los percentiles P_long/P_short se calculan sobre **todo el dataset** (6 años, incluyendo datos del futuro relativo al fold). Tiene look-ahead bias sutil. Mantiene compatibilidad con sweeps históricos.

    - **Modo strict (con `--strict-walk-forward`)**: en cada fold, los percentiles se calculan **solo con datos hasta `train_end`**. Es metodológicamente correcto. ~1.5-3x más lento.

    **Pendiente**: correr el sweep estricto en local y comparar resultados con el actual (PF=1.65 P15/P97). Documentado en [ROADMAP.md](ROADMAP.md). **NO corre en VPS** — el bot en producción sigue con `sweep_best.yaml` viejo hasta que se decida explícitamente actualizarlo.

    **Tests**: `tests/stress/test_sweep_strict_walkforward.py` con 5 tests, incluyendo uno que prueba directamente que no hay look-ahead (verifica que ninguna señal tenga timestamp posterior a `train_end` de su fold).

18. **Cobertura de tests críticos del risk management (27/05/2026)**: durante una auditoría del proyecto se detectó que 4 componentes críticos del bot no tenían tests directos. Eso significaba que un refactor podía romper el risk management sin que CI lo detecte. Se escribieron 57 tests nuevos cubriendo:

    - **`tests/health/test_circuit_breaker.py`** (12 tests): trigger/expiration/restauración desde DB, idempotencia, edge cases de boundaries temporales. Mockea `src.db`.

    - **`tests/health/test_frozen_pairs.py`** (16 tests): threshold de 5 SL consecutivos, racha rota por TP/time_exit, las 3 condiciones de unfreeze (precio +10%, funding neutral, volumen $20M), alerta única tras 48h, no re-freeze. Mockea `src.db` y `executor`. Tiene fixture autouse que limpia el set en memoria `_alerted_48h` entre tests.

    - **`tests/health/test_executor_open_position.py`** (15 tests): validación de stake inválido/excede equity, cálculo de quantity = stake/price **SIN leverage** (guardia explícita contra reintroducción del bug del 27/05), SL/TP simétricos LONG/SHORT, fees sobre stake, persistencia de stake en metadata JSON.

    - **`tests/health/test_can_open_trade.py`** (14 tests): cada uno de los 7 chequeos aislado + orden de prioridad (CB > frozen > slots > duplicada > liquidez > daily DD > total DD) + happy path. Verifica short-circuit correcto (early return cuando un check falla).

    **Estrategia general**: mockear `src.db` con `unittest.mock.AsyncMock`. Tests aislados, deterministas, rápidos (suite completa <2 seg). NO requieren DB real.

    **Total suite**: 74 → 131 tests OK.

    **Lo que NO cubren** (importante para evitar falsa confianza):
    - Errores reales de conexión a Binance (timeouts, rate limits, WS desconexión).
    - Bugs del collector como el "collector zombie" (requería test E2E con DB real).
    - Race conditions entre `manual_trade.py` y el bot principal.
    - Live mode del executor con ccxt.
    - Decisiones de estrategia equivocadas (los tests validan que el código hace lo que dice, no que sea la decisión correcta).

    **Documentado en .tex**: ver sección "Tests automáticos del bot" del `docs/guia_alpha_bot.tex` (escrita siguiendo el style guide).

19. **Arreglo de los 7 hallazgos de severidad pendientes (28/05/2026)**: el examen sorpresa del 27/05 dejó 7 hallazgos con severidad (4 ALTO + 3 MEDIO) que NO se habían arreglado. El 28/05 se resolvieron todos:

    **ALTO #1** — N+1 query en `src/signals/funding_rate/live.py`: `_load_cumulative` hacía 1 query por cada par (8 round-trips a Postgres por signal cycle). Fix: una sola query batch con `WHERE symbol = ANY(%s)` + agrupar en Python.

    **ALTO #2** — `except` silencioso en `src/main.py:121`: el cleanup del `collector_task` atrapaba `Exception` y hacía `pass`. Era una bomba estilo collector zombie. Fix: separar `asyncio.CancelledError` (esperado, pass silencioso) de `Exception` (loguear con `exc_info=True`).

    **ALTO #3** — RSS sin retry en `src/sensors/macro_calendar.py`: si ForexFactory estaba lento o caído, el bot perdía el alerta del día con un solo intento. Fix: 3 intentos con backoff exponencial (0s, 2s, 8s). Tras el 3er fallo se eleva a `log.error` (visible en monitoreo).

    **ALTO #4** — Magic numbers en `tests/health/test_strength_formula.py`: tests hardcodeaban `percentile_long=15, percentile_short=97`. Fix: parametrizar con `@pytest.mark.parametrize` sobre 6 pares de percentiles (incluido P15/P75 del sweep estricto). Ahora validan **propiedades matemáticas invariantes**, no resultados contra un valor del config. 6 tests → 26 tests parametrizados.

    **MEDIO #5** — Race condition en `tools/ops/manual_trade.py`: el script podía duplicar el PnL del portfolio si el bot cerraba el trade entre el SELECT inicial y el UPDATE manual. Fix: UPDATE condicional con `WHERE id=%s AND exit_time IS NULL RETURNING id`. Si el bot ganó la carrera, manual aborta limpio sin llamar a `record_trade_close`.

    **MEDIO #6** — State mutation sin lock en `src/sensors/*.py`: los sensores mutan estado interno sin locks. Hoy es seguro porque se llaman secuencialmente desde un único loop. Fix: documentar el invariante explícito en `src/sensors/__init__.py` con bloque "INVARIANTE CRÍTICO" que advierte cuáles condiciones lo romperían (llamadas concurrentes, multi-task sharing, threads). Si futuro refactor viola eso, encuentra el aviso antes del bug.

    **MEDIO #7** — Memory leak lento en `_alerted` set de `macro_calendar.py`: housekeeping solo limpiaba entries cuyo evento volvía a aparecer en el RSS. Eventos pasados nunca vuelven → quedaban para siempre (~365 entries muertos/año). Fix: parsear fecha de la key y filtrar las del pasado (> 7 días).

    **Validación**: suite completa 131 → **151 tests OK** (los 20 extra son por el parametrize del #4).

    **Lo que NO se arregló (Fase 3 o largo plazo)**:
    - Tests E2E del signal_loop (requiere infra DB de test).
    - Tests del live mode del executor.
    - Tests de integración contra DB real.
    - ~~Bug latente en `src/ml/features.py:94`~~ **ARREGLADO 09/09/2026**: el guard
      preguntaba por `hasattr(ts, 'hour')` y usaba `ts.dayofweek`, que existe en
      pandas.Timestamp y no en datetime — y la DB devuelve datetime. Cubierto por
      `tests/health/test_ml_deshabilitado.py`.

    **Documentado en .tex**: subsección "Los 7 hallazgos pendientes y su resolución" dentro de "Tests automáticos del bot".

## Criterios para Pasar a Live

### ⚠️ Los de abajo son de la estrategia de FUNDING, que está MUERTA (histórico)

Hablan de "trades cerrados", "Profit Factor" y "edge por trade": conceptos de una estrategia de
entradas y salidas discretas. **La estrategia que corre hoy (trend following) no tiene trades con
PF** — tiene posiciones que duran meses. Aplicarle estos criterios no tiene sentido.

Esto además cierra parcialmente el pendiente del 10/06 ("hay TRES versiones contradictorias de los
criterios de go-live"): las tres eran de la misma estrategia muerta. No se unificaron porque ya no
aplican a nada; quedan como registro histórico.

<details>
<summary>Criterios históricos de la estrategia de funding</summary>

1. Mínimo 30 trades cerrados en paper trading
2. Profit Factor > 1.3 (neto de fees)
3. Edge por trade > 0.5%
4. Max drawdown < 18%
5. Resultados de paper consistentes con backtest

(El `.tex` tenía una versión más exigente: 150 trades + validar ambas direcciones. `report.py` una
tercera: 30 trades, DD<15%, edge $1.)
</details>

### Los VIGENTES (trend following, desde 07/08/2026)

Están implementados y se ven en vivo en el panel "Criterios para pasar a dinero real"
(`localhost:3010`), separados a propósito en dos grupos:

**Plomería** — lo único que un paper corto puede validar:
1. El bot toma su decisión todos los días, sin huecos
2. Los datos llegan frescos (menos de 6h)
3. Ejecutó al menos una orden de verdad

**Riesgo** — vigilancia continua:
4. Caída máxima < 35%
5. Capital por encima del 65% del inicial

**Estadístico** — marcados como NO EVALUABLE hasta que pase el tiempo:
6. Rinde parecido al backtest → **necesita ~4,7 años** para distinguir señal de suerte (Sharpe 1,18)
7. Aguantó un ciclo entero (un bull y un bear)

**La honestidad que hay que mantener**: los criterios 6 y 7 NO se cumplen esperando dos meses. A 2
meses el 51% de las ventanas no tiene ni un cambio de señal y hay 29% de probabilidad de terminar
negativo por azar. Cualquier conclusión sacada de un paper corto tiene más chance de ser errónea
que correcta. La decisión de ir a real depende del backtest de 6 años (ya hecho, con paridad
verificada), no de esperar más.

Para ir a real: API keys **spot** en .env + `paper_trading.enabled: false`. El código live ya está.

## Performance esperada de la estrategia de funding

> Era la sección 11 del README operativo. Las varas vigentes están en `docs/MANUAL.md` §11.

Esta sección sirve como **vara de medición**: si las métricas del bot en producción se desvían de estos números, hay algo que investigar.

> **Nota importante**: los números de "real (paper)" se actualizan a mano cuando vale la pena. La fuente viva está siempre en la DB. Esta sección refleja el **arranque del nuevo experimento al 28/05/2026** con la config del sweep estricto (P15/P75). Los números de "real (paper)" se van a poblar a medida que pase el tiempo. El experimento previo (P15/P97, 42 días) está archivado en LOCAL como tablas `*_42d`.

### Backtest (sweep estricto walk-forward del 28/05/2026)

Configuración óptima sobre ~6 años de datos (2020-2026), 19 pares aprobados, **70 folds**, **8.820 combinaciones evaluadas con walk-forward estricto (sin look-ahead bias)**:

| Métrica | Valor |
|---|---:|
| Profit Factor promedio | **1.484** |
| Consistency (% de folds con PF > 1.0) | **83%** |
| Win rate por trade | ~37% |
| Edge promedio por trade | **~0.445%** ($0.89 con stake fijo $200) |
| Max drawdown peor fold | **14.74%** |
| Max drawdown promedio mensual | 4.23% |
| Trades por mes (promedio) | ~61 |

**Retorno mensual esperado**:

| Escenario | % mensual |
|---|---:|
| Backtest puro (stake fijo $200 / balance $1000) | **+5.4%** |
| Producción con sizing dinámico (~50% del cash promedio) | **+8% a +13%** (rango realista con compounding + risk limits) |

**Meses buenos vs malos** (basado en consistency 83%, **no** en win rate):

- De cada 12 meses esperados: **~10 meses RENTABLES** (PF > 1.0), **~2 meses PERDEDORES**.
- Un mes "perdedor" no es catástrofe — es un mes con PF < 1.0. El peor mes histórico del backtest fue -14.74%, todavía bajo el threshold del circuit breaker (18%).

**Forma de la estrategia**: pocas ganadoras grandes, muchas perdedoras chicas. Solo ~1 de cada 10 trades llega al TP de 8%; la mayoría sale por time_exit a las 24h con PnL chico positivo o negativo. Win rate 37% pero PF > 1 porque las ganadoras (TP=8%) son mucho más grandes que las perdedoras (SL=1.5%).

> **Diferencia con el sweep viejo (15/04/2026, P15/P97 PF=1.65)**: el viejo tenía look-ahead bias en los percentiles globales — calculaba P15/P97 sobre todos los 6 años, incluyendo el futuro relativo a cada fold de test. El sweep estricto del 28/05 corrige eso recalculando percentiles dentro de cada fold solo con datos hasta `train_end`. El PF bajó 10% (1.65 → 1.48), pero los números actuales son los honestos. **P_short pasó de 97 → 75, lo que implica muchísimos más SHORTs en producción** que con la config vieja. Ver `docs/guia_alpha_bot.tex` sección "El sweep tenía look-ahead bias y se corrigió" para detalle completo.

### Real (paper trading, arranque 28/05/2026)

Tabla a poblar a medida que pase el tiempo. El día 1 es 28/05/2026 ~12:17 UTC.

| Métrica | Valor | vs backtest |
|---|---:|---|
| Trades cerrados | (a medir) | — |
| Win rate | (a medir) | esperado ~37% |
| Profit Factor | (a medir) | esperado 1.48 |
| Edge avg por trade | (a medir) | esperado ~0.445% |
| PnL neto | (a medir) | — |
| Equity peak / actual | (a medir) | — |
| Max drawdown | (a medir) | tolerable hasta 14.74%, threshold CB en 18% |

### Lo que vale vigilar

#### 🟢 En rango esperado
- **Win rate cerca de 37%**: confirmado por backtest sobre 4274 trades.
- **Drawdown <10%** en los primeros 30 días: el peor mes histórico fue 14.74%, así que llegar a 12-14% es estresante pero esperable.
- **Trades/mes cerca de 61**: el promedio del backtest.
- **Distribución de exits asimétrica**: muchos time_exit, varios SL, pocos TP. La forma asimétrica de la estrategia.
- **Aparecen SHORTs con frecuencia**: con P_short=75 los SHORTs no son raros como en la config vieja.

#### 🟡 Por debajo del backtest, vigilar
- **PF entre 1.0 y 1.3**: en rango razonable pero no alcanza para live todavía. Esperar más trades antes de concluir.
- **PF entre 1.3 y 1.48**: cerca del backtest. Bien.

#### 🔴 Si pasa esto, alarma
- **PF cae por debajo de 1.0** sostenido (más de 30 trades): hay un problema estructural.
- **MaxDD supera 12%**: empieza a estresar el threshold de 18%.
- **Una racha de 5+ SL consecutivos en el mismo par**: el sistema de freeze se activa solo (5 SL → freeze).
- **0 SHORTs en 30+ días**: con P_short=75 esto sería estructuralmente raro (a diferencia del experimento viejo con P_short=97). Revisar percentiles globales y data del collector.
- **Días sin generar señales**: con percentiles P15/P75 puede pasar 1-2 días sin trades; **3+ días seguidos sin señales es raro**, vale revisar.

### Criterios para pasar a live

Recordatorio del checklist (también en CLAUDE.md). Se cuentan desde el 28/05/2026, **no acumulando con los 107 trades del experimento viejo**:

| Criterio | Threshold | Estado actual |
|---|---|---|
| Trades cerrados | ≥ 30 | día 1 |
| Profit Factor | > 1.3 | (a medir) |
| Edge por trade | > 0.5% | (a medir) |
| Max drawdown | < 18% | (a medir) |
| Resultados consistentes con backtest | "razonable" | (a medir) |

## Reflexión sobre arquitectura y diseño (27/05/2026)

Durante el debugging del collector zombie quedó evidente que la organización del proyecto **es buena en algunos aspectos y mejorable en otros**. Para registro honesto, futuras sesiones y futuras decisiones:

### Lo que está bien diseñado

- **Separación core/adapter** en `src/signals/funding_rate/`: la matemática vive en `core.py` (puro, sin I/O), y los adapters (`live.py`, `backtest.py`) traducen datos. Eso garantiza que paper, live y backtest aplican la misma fórmula. Es un patrón sólido y poco común en bots caseros.
- **Configuración separada del código**: `config/pairs.yaml`, `config/user.yaml`, `config/infra.yaml`, `config/sweep_best.yaml`. Cada uno con dueño claro.
- **Mandamientos de ARCHITECTURE.md**: tener reglas explícitas (un archivo/una responsabilidad, una cosa/un lugar, no consolidar sin aprobación) es una decisión de diseño deliberada. Pocos proyectos personales lo tienen.
- **Sistema de migraciones Alembic**: las refactorizaciones de schema están versionadas.
- **Dos loops concurrentes (signal/exit)**: la elección de cadencias distintas (1h vs 2min) está bien justificada y resuelve un problema real (SL ejecutado al precio del SL, no de mercado).
- **Persistencia de estado crítico en DB**: circuit breaker, pares freezeados, snapshots. Sobrevive reinicios.

### Lo que NO está bien diseñado (deuda técnica detectada)

1. **No hay heartbeat por componente**. El bot puede tener uno de sus 5 loops del collector caído por 42 días sin que se entere nadie. Esto es lo más grave. El monitoreo actual es "está vivo el proceso de systemd" + "Telegram me avisa de trades", lo cual es insuficiente.

2. **`try/except` que tragan excepciones sin loggear**. Lo encontrado en `src/collector/main.py` (ya arreglado) era el caso obvio, pero la pregunta abierta es: ¿hay otros lugares donde un crash silencioso podría estar pasando? Vale la pena un audit. Lo que el equipo no ve, no lo arregla.

3. **Logs distribuidos en lugares poco evidentes**. Para investigar el collector zombie hubo que mirar: `journalctl -u alpha-bot`, `logs/alpha_bot.log`, timestamps de tablas en DB (`funding_rates`, `open_interest`, `candles`), conexiones TCP del proceso (`ss -tnp`), filesystem (`stat`), bash_history (no había). **5+ lugares distintos para reconstruir el estado real**. Esto es síntoma de que **no hay un único panel/comando de "estado del bot"**. Un `tools/ops/healthcheck.py` que imprima en una pantalla: estado de cada loop, freshness de cada tabla, último error, posiciones abiertas, pares freezeados — resolvería esto.

4. **Decisiones de diseño no documentadas**. El comportamiento del `_funding_loop` sobreviviendo como task huérfana es un accidente, no una decisión. Pero el código no lo aclara. Si alguien refactoreara `src/collector/main.py` para que `_funding_loop` no sea el primero en la lista, rompería todo sin saberlo. **El código sano explica sus invariantes**.

5. **Bug pre-existente en `tools/periodic/discovery.py`**: pasaba `db_module=db` a una función que no acepta ese kwarg. El script estaba roto sin que nadie lo notara hasta que se intentó usar. Mismo patrón: refactorización que olvidó actualizar el caller. Arreglado el 27/05/2026.

### Veredicto general

**Profesionalmente: el proyecto está por encima del promedio de bots personales** (separación de capas, configuración, migraciones, mandamientos escritos). Pero **NO está al nivel de un sistema profesional de trading**, principalmente por **falta de observabilidad operativa**. Un quant fund no tolera 42 días de un componente caído sin alertas — tendría dashboards de Prometheus/Grafana con SLOs, alerting basado en freshness de datos, post-mortems de incidentes.

Lo bueno: la arquitectura del **dominio** (estrategia, risk, executor) es decente. Lo que falta es la arquitectura del **runtime** (observabilidad, healthchecks, alertas estructurales).

### Acciones pendientes (prioridad)

1. **Alta**: agregar healthcheck que chequee freshness de tablas y avise por Telegram si alguna se atrasa más de X horas.
2. **Alta**: auditar otros `try/except Exception:` del proyecto para asegurar que loggean.
3. **Media**: agregar tests E2E que validen "el bot arranca, el collector inserta una fila en cada tabla en N segundos". Habría detectado este bug en CI.
4. **Baja**: agregar comando `tools/ops/status.py` que muestre estado consolidado.
5. **Baja**: documentar invariantes implícitos en el código (ej. orden de tasks en collector).

Esta sección existe para tener referencia honesta del estado de la ingeniería, no solo del comportamiento del bot. Y para que futuras sesiones de Claude lean esto antes de proponer "agreguemos feature X" — primero estabilizar lo que ya está.
