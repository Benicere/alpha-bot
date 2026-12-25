# Arquitectura — Alpha Bot

> **Para:** quien mantiene + IA · **Clase:** VIVO · **Revisado:** 03/12/2026
> **Responde:** ¿cómo está armado el sistema, qué hace cada pieza y qué invariantes no se rompen?
>
> Las **reglas** para escribir código (los 13 mandamientos y sus excepciones) están en
> [`RULES.md`](RULES.md); hasta el 03/12/2026 ese archivo se llamaba `ARCHITECTURE.md`. Cómo se
> opera: [`MANUAL.md`](MANUAL.md). Qué corre hoy y con qué números: [`ROADMAP.md`](ROADMAP.md) > Estado.
> En los comandos, `$VPS`, `$VPS_DIR`, `$VPS_USER`, `$VPS_HOST` son los datos del VPS
> (valores en `docs/private/INFRA.md`, no versionado).

## Índice
1. [El problema que resuelve el diseño](#1-el-problema-que-resuelve-el-diseño)
2. [Vista general](#2-vista-general)
3. [Componentes](#3-componentes)
4. [Modelo de datos](#4-modelo-de-datos)
5. [Flujos clave](#5-flujos-clave)
6. [Invariantes](#6-invariantes)
7. [Configuración, infraestructura y secretos](#7-configuración-infraestructura-y-secretos)
8. [Riesgos y mitigaciones](#8-riesgos-y-mitigaciones)
9. [Puntos de extensión](#9-puntos-de-extensión)
10. [Lo que este documento NO cubre](#10-lo-que-este-documento-no-cubre)

## 1. El problema que resuelve el diseño

Un bot de trading en paper que corre solo en un VPS chico, donde **lo que se mide tiene que ser
lo que se validó**. El proyecto perdió seis veces resultados porque una herramienta asumía algo
distinto de lo que el bot hacía (ver [`postmortems/2026-06_la_herramienta_asume.md`](postmortems/2026-06_la_herramienta_asume.md)).
De ahí salen las tres ideas del diseño:

- **Una estrategia por módulo**, con sus tablas y su entry point, y un selector en `src/main.py`
  que se niega a arrancar si hay dos activas. Apagar una es una línea de config; no se borra nada.
- **Lógica pura separada de la I/O** (`core.py` en cada estrategia): lo mismo corre en paper,
  en real, en el backtest y en el replay que verifica la paridad.
- **Lo que está vivo se mide desde afuera** (healthcheck por cron, SLOs, tablero), porque un
  proceso `active` no dice nada sobre si funciona.

## 2. Vista general

Qué corre hoy (trader DeepSeek, EXP-04/05/06, desde el 02/11/2026):

```
                     VPS (systemd: alpha-bot.service, python -m src.main)
┌──────────────────────────────────────────────────────────────────────────────┐
│ src/main.py ── selector ──► src/llm_main.py                                  │
│                              │                                               │
│   src/llm_trader/loop.py (cada 15 min) ── 16:30 NY ──► ciclo.py              │
│     ├─ consigna.py + core.py (lo pre-registrado) ──► cerebro.py ──► DeepSeek │
│     ├─ mercado.py (Binance spot + Yahoo) ──► ejecucion.py (pendientes)       │
│     └─ portfolio.py (todo derivado de llm_*)                                 │
│   src/llm_trader/vigia.py (margen de la cartera 6, WebSocket + Yahoo)        │
│   src/collector/ (funding y velas de la whitelist, mismo proceso)            │
│                              │                                               │
│                              ▼                                               │
│                PostgreSQL local del VPS (tablas llm_*, slo_samples, ...)     │
│   cron: tools/ops/healthcheck.py (cada hora, alerta por Telegram)            │
│   cron: tools/ops/revisar_condiciones.py (23:10 UTC, tabla llm_condiciones)  │
└───────────────────────────────┬──────────────────────────────────────────────┘
                                │ túnel SSH (VPS:5432 → PC:5433)
┌───────────────────────────────▼──────────────────────────────────────────────┐
│ PC: Grafana en Docker (3010 lo que corre; 3011-3013 archivados), pgAdmin,    │
│     chat de la maqueta (tools/reino, 127.0.0.1:8377), scripts/*.bat          │
└──────────────────────────────────────────────────────────────────────────────┘
```

Las estrategias anteriores (trend, carry, funding) siguen en el código, apagadas. Sus flujos
están en §5.2 y §5.3; su historia, en [`ARCHIVED_STRATEGIES.md`](ARCHIVED_STRATEGIES.md).

## 3. Componentes

### 3.1 Archivos clave

**La estrategia que corre HOY (trader DeepSeek, EXP-04, desde 02/11/2026):**
```
src/llm_trader/core.py            → Lógica PURA y lo PRE-REGISTRADO: activos, variantes, modelo,
                                    horario, límites, validación de la respuesta, azar, puntaje.
src/llm_trader/consigna.py        → Lo que se le dice al modelo. Idéntico para la 1 y la 2 salvo el
                                    párrafo de internet; la 5 = la 1 + la regla de los cortos; la 6 =
                                    la 5 con la regla del apalancamiento + una línea con su margen
                                    (ver RULES.md E3, tests/test_llm_cortos.py y
                                    tests/test_llm_apalancado.py).
src/llm_trader/cerebro.py         → API de DeepSeek: chat con herramientas, Search/Fetch, saldo.
                                    Relee la clave del .env en cada vuelta.
src/llm_trader/mercado.py         → Precios: Binance spot (cripto) y Yahoo Finance (ETFs).
src/llm_trader/ejecucion.py       → Pendientes: cripto enseguida, ETFs al precio de apertura.
src/llm_trader/ciclo.py           → La decisión del día de las 6 carteras y el arranque conjunto
                                    (la 5 y la 6 arrancan solas, con el experimento ya en marcha).
src/llm_trader/vigia.py           → El margen de la 6, precio a precio (WebSocket de Binance + Yahoo),
                                    y su liquidación. No llama a DeepSeek.
src/llm_trader/loop.py            → El reloj (15 min): decisión, pendientes, snapshots, predicciones.
src/llm_main.py                   → Entry point. Arranca aunque no haya clave.
tools/ops/deepseek.py             → ¿La clave anda? ¿Cuánto saldo queda? (no gasta nada)
scripts/cargar_clave_deepseek.bat → Copia la clave del .env de la PC al VPS y la verifica.
```

**La estrategia que corrió del 07/08 al 02/11/2026 (trend following, archivada):**
```
src/trend/core.py                 → Lógica PURA: MA200, vol targeting, pesos objetivo, órdenes.
                                    Los parámetros viven ACÁ y no en config/ a propósito (ver
                                    RULES.md > Excepciones vigentes > E1). Si los tocás,
                                    re-corré el replay o el bot deja de ser lo validado.
src/trend/live.py                 → TrendExecutor: precios SPOT reales, órdenes, historial diario.
                                    Se niega a operar si los datos están atrasados +3 días.
src/trend/portfolio.py            → Efectivo, tenencias y equity, TODO derivado de trend_trades
                                    (fix de raíz del bug de contabilidad del carry).
src/trend/loop.py                 → Una decisión por día (el backtest usa cierres diarios).
src/trend_main.py                 → Entry point. Universo FIJO BTC+ETH, con el porqué escrito.
tools/analysis/trend_replay.py    → Verifica que el core real reproduce el backtest. CORRERLO
                                    ante cualquier cambio de parámetros.
```

**Estrategias apagadas (no borradas):** `src/carry/` + `src/carry_main.py` (carry delta-neutral,
corrió 13/06–07/08) y todo lo de abajo (la de funding, la original).

**Infraestructura compartida** (collector, DB, Telegram, sensores) y estrategia de funding:
```
src/main.py                       → Bootstrap + selector de estrategia (aborta si hay 2 activas).
src/loops/signal_loop.py          → Signal loop (cada 1h): genera y cachea señales.
src/loops/exit_loop.py            → Exit loop (cada 2min): chequea SL/TP/time, cierra y abre.
src/loops/daily_summary.py        → Resumen diario por Telegram (medianoche UTC).
src/execution/executor.py         → Abre/cierra trades con precios real-time de Binance.
src/execution/portfolio.py        → Equity tracking, snapshots, benchmarks.
src/execution/risk/               → circuit_breaker.py + frozen_pairs.py + liquidity.py + risk_checks.py
src/signals/funding_rate/         → core.py (lógica común) + backtest.py + live.py
src/collector/                    → main.py + pairs.py (sirve whitelist) + funding/candles/open_interest
                                    (el WebSocket de liquidaciones se sacó el 19/11/2026: no guardaba nada
                                    desde el 15/04; la tabla `liquidations` queda congelada como registro)
src/pairs.py                      → Registry: lee config/pairs.yaml y expone whitelist/approved/blacklist al resto del código.
src/sensors/                      → A/B/C: macro_detector.py + btc_regime.py + macro_calendar.py. Sensores INFORMATIVOS (no actuadores). Se invocan desde signal_loop._evaluate_sensors().
src/utils/telegram.py             → Alertas push (open, close, start, stop, error, circuit breaker, macro_skew, btc_regime_change, macro_event).

config/user.yaml                  → Vos editás. paper/live, max_leverage, DD thresholds, logging.
config/pairs.yaml                 → Single source of truth: whitelist + approved + permanent_blacklist + non_crypto_bases.
config/sweep_best.yaml            → Autogenerado por el sweep. Percentiles, SL, TP, holds. NO editar a mano.
config/infra.yaml                 → DB, Telegram, Binance API.
.env                              → Secrets (DB password, Telegram token, Binance API keys).

tools/periodic/sweep.py           → Sweep de parámetros (numpy + multiprocessing). Lee config/pairs.yaml > approved.
tools/periodic/discovery.py       → Descubrimiento trimestral: top N → filtros → backfill → pair ranking → output para whitelist.
tools/analysis/pair_ranking.py    → Ranking por par con validación bull/bear (para análisis puntual).
tools/analysis/backtest_single.py → Backtest de una sola config con detalle de trades.
tools/ops/manual_trade.py         → Operación manual sin parar el bot: open/close/status/unfreeze.
tools/ops/backfill_extended.py    → Backfill histórico desde data.binance.vision.

scripts/sync_db.py                → Espejo VPS<->local. --pull baja del VPS, --push sube, sin flags hace ambas.
scripts/vps_tunnel.ps1            → Levanta el túnel SSH (VPS:5432 → localhost:5433).
```

### 3.2 Layout del repo

```
alpha_bot/
├── README.md / README.es.md # Vidriera (inglés / español)
├── CLAUDE.md               # Guía para la IA: qué leer, qué no romper (apunta, no copia)
├── pyproject.toml          # Config de ruff y mypy
├── pytest.ini              # Config de pytest
├── alembic.ini             # Config de migraciones
├── docker-compose.yml      # Grafana (4 instancias, una por estrategia) + pgAdmin
├── config/
├── docs/                   # MANUAL, ARCHITECTURE (este), RULES, ROADMAP, slos, decisions/,
│                           # postmortems/, ARCHIVED_STRATEGIES, guia_alpha_bot.tex (LA guía) +
│                           # private/ (ignorado: datos del VPS)
├── grafana/                # Dashboards por estrategia: llm (3010) / trend (3013) / carry (3012) / legacy (3011)
├── logs/                   # Logs del bot (creado en runtime)
├── migrations/
├── reports/                # Outputs de análisis (NO se borran solos)
│   ├── sweeps/             # CSVs de cada sweep, con fecha
│   ├── experimentos/       # EXP-01 a 04 con criterio pre-registrado
│   └── archive/            # CSVs y logs superados
├── scripts/
│   ├── hooks/pre-commit    # Corre los tests antes de cada commit
│   ├── instalar_hooks.bat  # Activa los hooks (una vez por clon)
│   ├── deploy_vps.ps1      # Deploy en 7 pasos con rollback
│   ├── backup_vps.ps1      # Trae un dump de la DB del VPS
│   ├── verificar_vps.ps1   # Compara el código local contra el del VPS
│   ├── levantar_todo.ps1   # Levanta tablero y chat, y muestra qué quedó andando
│   ├── abrir_reino.ps1     # Servidor del chat + maqueta 3D
│   ├── ver_tablero.ps1     # Levanta túnel + Docker + Grafana + navegador
│   ├── cargar_clave_deepseek.ps1 # Copia DEEPSEEK_API_KEY al VPS y la verifica (.bat al lado)
│   ├── vps_tunnel.ps1      # Túnel SSH (VPS:5432 → localhost:5433)
│   ├── agregar_swap_vps.sh # Swap del VPS (requiere root; ya aplicado 09/09)
│   └── sync_db.py          # Espejo VPS ↔ local
├── sql/schema.sql          # Schema base (lo aplica la migración baseline)
├── src/                    # Código del bot
│   ├── llm_trader/         # ★ LO QUE CORRE: el trader DeepSeek (core, consigna, cerebro, mercado,
│   │                       #   portfolio, ejecucion, ciclo, loop)
│   ├── llm_main.py         # ★ Entry point del trader DeepSeek
│   ├── trend/              # Trend following (corrió 07/08–02/11, archivado; lo único validado para real)
│   ├── trend_main.py       # Entry point del trend
│   ├── main.py             # Bootstrap + selector de estrategia (llm_trader / trend / carry)
│   ├── carry/              # Carry delta-neutral (apagado, no borrado)
│   ├── loops/              # Signal loop + exit loop (estrategia de funding, archivada)
│   ├── signals/            # funding_rate, open_interest, liquidations
│   ├── execution/          # executor, portfolio, risk
│   ├── collector/          # Recolección de datos de Binance
│   ├── sensors/            # A/B/C: contexto de mercado (informativos)
│   ├── backtest/           # Motor del backtest + métricas
│   ├── ml/                 # Scorer LightGBM (deshabilitado)
│   ├── db.py               # Pool de conexiones + fetch_required()
│   ├── config.py           # Carga config/*.yaml
│   ├── pairs.py            # API única para consultar pares
│   └── utils/              # Telegram, logging, compat
├── tests/                  # ver el README de cada carpeta (el conteo lo dice pytest)
│   ├── health/             # salud del código operativo
│   ├── stress/             # validación estadística de las herramientas
│   ├── e2e/                # contra un PostgreSQL de verdad (pytest -m e2e)
│   └── test_*.py           # las estrategias (trader DeepSeek y trend) + paridad del motor
├── tools/                  # Scripts ejecutables (ver tools/README.md)
│   ├── analysis/           # trend_replay (paridad), simlab (motor único), backtest…
│   ├── ops/                # status, healthcheck, deepseek (clave y saldo), verificar_backup, resumen_semanal
│   ├── periodic/           # sweep, discovery
│   └── ml/                 # Entrenamiento del scorer
├── web/                    # Sitio del proyecto (el "libro de correcciones")
│
│   # ── Registros de exploración: HISTÓRICOS, no se tocan ──
├── patio_de_recreo/        # 84 corridas de 9 mecánicas en cripto → sobrevivió el trend
├── Alternativas/           # ALT-01..05: carry, arbitraje, basis, cascadas, momentum
└── afuera/                 # ~1.700 corridas FUERA de cripto (09/2026) + 5 agentes
```

### 3.3 El chat de la maqueta (05/11/2026)

**`tools/reino/` + `scripts/abrir_reino.bat`.** La maqueta 3D (`Desktop/alpha-bot-reino.html`,
fuera del repo) tiene un chat abajo de los cuatro banderines: le preguntás algo del proyecto,
DeepSeek lo busca y lee en los archivos, contesta y arma una animación con cámara. Corre SOLO en
la PC: no toca al bot, no lee la base y no escribe nada en el VPS.

**Qué hay que saber para tocarlo:**

- **La clave no está en el HTML ni puede estar.** La página habla con un servidor local
  (127.0.0.1:8377) que la lee del `.env`. Ese servidor también sirve la página: permitirle entrar
  desde `file://` abriría la puerta al origen `null`, y por ahí a cualquier sitio de internet con
  un iframe aislado. Por eso el chat solo anda abriendo con `abrir_reino.bat`.
- **Lo que sale de la PC pasa por `corpus.py`.** Entra lo que está en una lista de extensiones, y
  se limpia ANTES de guardarse en memoria: expresiones para IPs, claves y mails, más cada valor del
  `.env` por coincidencia exacta. Esto último existe porque el test contra el `.env` real encontró
  el ID del chat de Telegram escrito en la guía: un secreto con forma de nada no lo atrapa ninguna
  expresión. Si agregás una variable al `.env`, queda tapada sola.
- **DeepSeek no ejecuta nada.** Sus herramientas son `buscar`, `leer` y `responder`. La animación
  es un guion en vocabulario cerrado (`guion.py`: enviar, bloquear, decir, disparar) que la página
  traduce a las funciones de las historias. Si le agregás una herramienta que escriba, se cae
  este argumento entero.
- **La cuenta es la misma que paga EXP-04.** Por eso hay tope mensual (US$ 1) y piso de saldo
  (US$ 5): debajo del piso el chat se apaga solo. El gasto del chat NO cuenta para
  `llm_trader.tope_mensual_usd`. El libro de costos está en `logs/reino_chat.jsonl` (sin preguntas).
- **No contamina el experimento**: no pasa por la consigna de las carteras y usa conversaciones
  aparte. Lo pre-registrado no se tocó (lo único nuevo en `src/` es `Cerebro.chat()`, un envoltorio).

**Medido el 05/11/2026 con la API real**: 2 preguntas, 6-7 rondas, ~25 s, **~$0,005 cada una**
(fuera de hora pico, con 80-90% de caché; en pico, el doble). Las cifras de sus respuestas se
verificaron contra los archivos y coincidieron.

**Cuándo NO funciona**: no ve la base en vivo, solo los archivos y la foto de datos de la página;
lee el proyecto una vez al arrancar el servidor; y lo que dice lo dice un LLM: cita sus fuentes,
pero una animación "armada por DeepSeek" no está verificada como las historias de la maqueta.

**La maqueta se actualizó el 19/11/2026** (seis carteras, cortos, apalancamiento, vigía, 12
historias). La foto de datos se saca con `python -m tools.reino.foto_datos` (lee la base del VPS
por el túnel y escribe la línea `DATOS` del HTML del Escritorio; `--json x` sólo la guarda). El
resto se edita a mano en el HTML: el detalle de cómo está armado, en la memoria del diorama.
**Para revisarla con Chrome headless** el render por software anda a <1 cuadro por segundo: abrir
con `?manual` y avanzar la simulación con `__dio.paso(.05)` sin dibujar (pisar
`G.composer.render`), y recién dibujar al final.

## 4. Modelo de datos

> Era la sección 12 del README operativo. Describe sobre todo las tablas de la estrategia de
> funding; las del trader son las `llm_*` (migraciones `b7c8d9e0f1a2` y siguientes) y las del
> trend las `trend_*`. La fuente de verdad del esquema son las migraciones de `migrations/`.

> Diagrama y guía de las tablas del schema. Sirve para hacer queries custom o entender qué guarda cada tabla.

#### Diagrama de relaciones

```
┌────────────────────┐
│  monitored_pairs   │  ← Whitelist persistida (sincronizada desde config/pairs.yaml)
│  - symbol (PK)     │
│  - is_active       │
└──────────┬─────────┘
           │ symbol
           │
   ┌───────┴────────────────┬───────────────────┬─────────────────┐
   ▼                        ▼                   ▼                 ▼
┌──────────────┐    ┌──────────────┐    ┌──────────────┐   ┌──────────────┐
│funding_rates │    │   candles    │    │open_interest │   │ liquidations │
│- symbol      │    │- symbol      │    │- symbol      │   │- symbol      │
│- timestamp   │    │- timestamp   │    │- timestamp   │   │- timestamp   │
│- rate        │    │- OHLCV       │    │- value_usd   │   │- size_usd    │
└──────────────┘    └──────────────┘    └──────────────┘   └──────────────┘
        │
        │ usado para calcular
        ▼
┌────────────────────┐         ┌────────────────────┐
│     signals        │         │  signal_rankings   │  ← Snapshot de TODOS los pares
│  - id (PK)         │         │  - id (PK)         │     (no solo los con señal)
│  - symbol          │         │  - symbol          │
│  - timestamp       │         │  - timestamp       │
│  - direction       │         │  - cumulative_*    │
│  - strength        │         │  - global_pct      │
│  - acted_on        │         │  - has_signal      │
└──────────┬─────────┘         └────────────────────┘
           │ signal_id
           ▼
┌────────────────────┐         ┌────────────────────┐
│      trades        │         │portfolio_snapshots │  ← Curva de equity
│  - id (PK)         │         │  - timestamp       │
│  - signal_id (FK)  │         │  - equity, cash    │
│  - symbol, side    │         │  - drawdown_pct    │
│  - entry/exit_time │         │  - peak_equity     │
│  - entry/exit_price│         └────────────────────┘
│  - pnl_usd, fees   │
│  - exit_reason     │
└────────────────────┘

┌────────────────────┐         ┌──────────────────────┐         ┌────────────────────┐
│   frozen_pairs     │         │circuit_breaker_state │         │   live_prices      │
│  - symbol (PK)     │         │  - id (PK, only 1)   │         │  - symbol (PK)     │
│  - frozen_at       │         │  - triggered_at      │         │  - price           │
│  - reason          │         │  - reason            │         │  - updated_at      │
│  - sl_count        │         │  - cooldown_until    │         └────────────────────┘
└────────────────────┘         └──────────────────────┘

┌────────────────────┐         ┌────────────────────┐
│    benchmarks      │         │  alembic_version   │
│  - timestamp       │         │  - version_num     │  ← Registro de migraciones
│  - btc_pct_change  │         └────────────────────┘
│  - portfolio_pct   │
└────────────────────┘
```

#### Tabla por tabla

| Tabla | Propósito | Quién escribe | Quién lee |
|---|---|---|---|
| `funding_rates` | Funding rate de Binance, 1 row cada 8h por par | `collector/funding.py` | `signals/funding_rate.py`, `tools/periodic/sweep.py` |
| `candles` | Velas 1h OHLCV por par | `collector/candles.py` | `backtest/engine.py`, análisis manual |
| `open_interest` | Snapshots de OI cada 5 min por par | `collector/open_interest.py` | `signals/open_interest.py` (deshabilitada) |
| `liquidations` | Liquidaciones de Binance. **Congelada**: sin filas desde el 15/04/2026; el WebSocket que la llenaba se sacó el 19/11/2026 | (nadie) | `signals/liquidations.py` (deshabilitada) |
| `monitored_pairs` | Espejo persistente de la whitelist | `collector/main.py` al iniciar | `signals/funding_rate.py` |
| `signals` | Cada señal generada (LONG o SHORT) con su strength | `main.py` (signal loop) | `executor.py`, análisis |
| `signal_rankings` | Snapshot horario de TODOS los pares (con o sin señal). Para Grafana | `main.py` (signal loop) | dashboards Grafana |
| `trades` | Cada trade abierto y cerrado | `executor.py` | `portfolio.py`, reportes, backtest |
| `portfolio_snapshots` | Curva de equity, cash, drawdown | `portfolio.py` | dashboards, criterios de circuit breaker |
| `frozen_pairs` | Pares freezeados por 5 SL consecutivos | `risk.py` | `risk.py` antes de cada apertura |
| `circuit_breaker_state` | Estado del circuit breaker (siempre 0 o 1 row) | `risk.py` cuando se dispara | `risk.py` al iniciar y antes de cada apertura |
| `live_prices` | Cache de últimos precios para Grafana | `executor.py` después de cada query | dashboards |
| `benchmarks` | Comparativa portfolio vs BTC hold | `portfolio.py` (snapshot diario) | dashboards |
| `alembic_version` | Registro de qué migración tiene aplicada | Alembic | Alembic |
| `llm_decisiones` | Cada decisión (o aviso) del trader DeepSeek por cartera y día: pesos, resumen, costo, tokens, búsquedas, error | `llm_trader/ciclo.py` | tablero 3010, healthcheck, status |
| `llm_predicciones` | Por activo y día: probabilidad de "sube mañana", tesis, precio de referencia y cómo se resolvió | `llm_trader/ciclo.py` y `loop.py` | el criterio del pre-registro, tablero |
| `llm_pendientes` | Objetivos de peso por activo que esperan ejecutarse (ETFs: en la apertura) | `llm_trader/ejecucion.py` | `ejecucion.py` |
| `llm_trades` / `llm_snapshots` | Órdenes y fotos de capital de las 6 carteras; la contabilidad sale de `llm_trades` (en la 5 y la 6, una tenencia puede ser negativa: es un corto) | `llm_trader/portfolio.py` | tablero, status |
| `trend_*_87d`, `carry_*_54d`, `*_42d`, `*_9d` | Experimentos archivados con sus datos (no los toca nadie) | los resets de `migrations/data/` | tableros archivados (3011–3013) |
| `slo_samples` | Mediciones de salud (decisiones, velas, memoria, Binance) | `utils/metricas.py` | healthcheck, tablero |

#### Tablas `_legacy` (solo en DB local)

Las tablas con sufijo `_legacy` (ej. `trades_legacy`, `funding_rates_legacy`) contienen los datos previos al fresh-start del 15/04/2026 — operación con pares manipulados (ARIA/SIREN/etc.) que se separó por una decisión deliberada de mantener la historia. **No las consume el bot.** Sirven solo para análisis retrospectivo y como evidencia de la lección que llevó al criterio actual de pares.

Ver [migrations/data/2026_04_30_separate_legacy_local.py](../migrations/data/2026_04_30_separate_legacy_local.py) para el detalle de la separación.

#### Queries útiles

```sql
-- Trades cerrados con detalles
SELECT symbol, side, entry_time, exit_time, exit_reason,
       ROUND(pnl_usd::numeric, 2) AS pnl, ROUND(pnl_pct::numeric, 3) AS pct
FROM trades WHERE exit_time IS NOT NULL ORDER BY entry_time DESC LIMIT 20;

-- Equity curve diaria
SELECT timestamp::date AS day,
       MAX(equity) AS peak, MIN(equity) AS valley,
       MAX(drawdown_pct) AS max_dd
FROM portfolio_snapshots GROUP BY day ORDER BY day DESC;

-- Última señal por par (con o sin trade)
SELECT s.symbol, s.timestamp, s.direction, s.strength, s.acted_on
FROM signals s WHERE s.id IN (
    SELECT MAX(id) FROM signals GROUP BY symbol
) ORDER BY s.timestamp DESC;

-- PF y win rate global
SELECT
    COUNT(*) AS n,
    ROUND(SUM(pnl_usd)::numeric, 2) AS pnl,
    ROUND((SUM(CASE WHEN pnl_usd > 0 THEN pnl_usd ELSE 0 END) /
           NULLIF(ABS(SUM(CASE WHEN pnl_usd < 0 THEN pnl_usd ELSE 0 END)), 0))::numeric, 2) AS pf,
    ROUND((COUNT(*) FILTER (WHERE pnl_usd > 0)::numeric / COUNT(*) * 100), 1) AS wr_pct
FROM trades WHERE exit_time IS NOT NULL;
```

## 5. Flujos clave

### 5.1 La decisión diaria del trader DeepSeek

1. `loop.py` se despierta cada 15 minutos. A las 16:30 de Nueva York (una vez por día, también la
   primera) llama a `ciclo.py`.
2. `ciclo.py` arma, para cada cartera de DeepSeek, la consigna (`consigna.py`) con los precios de
   `mercado.py`; `cerebro.py` le pregunta a DeepSeek (la 1, la 5 y la 6 con búsqueda en internet).
   `core.py` valida la respuesta (hay hasta 3 intentos por día; los avisos de clave, saldo o tope
   no los gastan).
3. Comprar y esperar y el azar deciden sin LLM, con las reglas de `core.py`.
4. `ejecucion.py` ejecuta cripto enseguida y deja los ETFs pendientes para la apertura del día
   hábil siguiente.
5. El loop toma snapshots y resuelve las predicciones de "sube mañana" (el criterio del pre-registro).
6. La cartera 6 (apalancada) la vigila `vigia.py` precio a precio; si el capital cae debajo del
   margen de mantenimiento, la liquida. No llama a DeepSeek.

Lo pre-registrado vive en `core.py` y la consigna en `consigna.py`: ver la excepción E3 de
[`RULES.md`](RULES.md) y los pre-registros de `reports/experimentos/04..06`.

### 5.2 El trend following (archivado)

Una decisión por día con cierres diarios: BTC y ETH sobre su media de 200 días → comprado,
abajo → efectivo, con la exposición escalada a un objetivo de volatilidad. `src/trend/live.py` se
niega a operar con datos de más de 3 días; `tools/analysis/trend_replay.py` verifica que el core
real reproduce el backtest.

### 5.3 La estrategia de funding (apagada): dos ciclos

El bot corre dos loops en paralelo vía `asyncio.create_task`:

1. **Signal loop (cada 1h)**: genera señales de funding rate, las ordena por strength descendente, y las cachea en una lista compartida. NO abre trades.
2. **Exit loop (cada 2min)**: chequea SL/TP/time en posiciones abiertas usando precios real-time de Binance, cierra las que correspondan, y llena slots libres con la mejor señal cacheada.

Esto resuelve el bug original donde el bot solo chequeaba exits cada 1h y ejecutaba SL al precio de mercado (no al precio de SL). Ahora:
- Exits se chequean cada 2 minutos con precios reales de Binance
- SL se ejecuta al precio de SL (simula stop order del exchange)
- TP se ejecuta al precio de TP (simula limit order)
- Cuando se libera un slot, inmediatamente se llena con la señal más fuerte disponible

#### Vista de alto nivel

```
┌──────────────────────────┐         ┌──────────────────────────┐
│   Binance Futures API    │         │   PostgreSQL (VPS:5432)  │
│  - funding rates (8h)    │         │  - funding_rates         │
│  - candles 1h            │         │  - candles               │
│  - open interest         │ ◄──────►│  - signals               │
│  - liquidations          │         │  - trades                │
│  - precios real-time     │         │  - portfolio_snapshots   │
└────────────┬─────────────┘         │  - signal_rankings       │
             │                       │  - frozen_pairs          │
             │ recolección 24/7      │  - circuit_breaker_state │
             ▼                       └─────────┬────────────────┘
┌──────────────────────────┐                   │
│      src/collector/      │                   │
│   (proceso aparte que    │ ─── escribe ─────►│
│    corre con el bot)     │                   │
└──────────────────────────┘                   │
                                               │
                                               │ lee
                                               ▼
                                  ┌─────────────────────────────────┐
                                  │       src/main.py               │
                                  │   (bootstrap + orquestador)     │
                                  │                                 │
                                  │  ┌───────────────────────────┐  │
                                  │  │ src/loops/signal_loop.py  │  │
                                  │  │       (cada 1h)           │  │
                                  │  │ - genera señales funding  │  │
                                  │  │ - cachea por strength     │  │
                                  │  │ - invoca sensores A/B/C   │  │
                                  │  └───────────────────────────┘  │
                                  │             │                   │
                                  │             ▼                   │
                                  │  ┌───────────────────────────┐  │
                                  │  │ src/loops/exit_loop.py    │  │
                                  │  │       (cada 2 min)        │  │
                                  │  │ - check SL/TP/time        │  │
                                  │  │ - llena slots libres      │  │
                                  │  │ - daily_summary @00:00UTC │  │
                                  │  └───────────────────────────┘  │
                                  └─────────────┬───────────────────┘
                                                │
                  ┌─────────────────────────────┼─────────────────────┐
                  │                             │                     │
                  ▼                             ▼                     ▼
        ┌─────────────────┐         ┌─────────────────┐    ┌─────────────────┐
        │  Telegram bot   │         │     Grafana     │    │ Binance Futures │
        │   (alertas)     │         │  (dashboards)   │    │  (paper o live) │
        └─────────────────┘         └─────────────────┘    └─────────────────┘
```

#### Vista técnica (mismo flujo, mapeado a archivos `.py` reales)

Mismo diagrama que el de "Vista de alto nivel", pero con los nombres reales de cada archivo del código. Útil cuando hay que tocar algo y necesitás saber dónde vive.

```
┌─────────────────────────────────┐    ┌──────────────────────────────┐
│   Binance Futures API (ccxt)    │    │  PostgreSQL (VPS:5432)       │
│  - funding rates (cada 8h)      │    │  Tablas críticas:            │
│  - candles 1h                   │    │   funding_rates, candles,    │
│  - open interest                │◄──►│   open_interest, signals,    │
│  - precios real-time (tickers)  │    │   signal_rankings, trades,   │
│                                 │    │   portfolio_snapshots,       │
└──────────────┬──────────────────┘    │   frozen_pairs,              │
               │                       │   circuit_breaker_state,     │
               │ writes (insert)       │   healthcheck_alerts,        │
               ▼                       │   sweep_results, benchmarks  │
┌──────────────────────────────────┐   │   monitored_pairs, live_prices│
│        src/collector/            │───┤                              │
│  main.py (orquestador, 4 loops): │   │  Schema en sql/schema.sql    │
│   - _funding_loop                │   │  Migraciones en migrations/  │
│   - _oi_loop                     │   └──────────┬───────────────────┘
│   - _candle_loop                 │              │
│   - _pair_refresh_loop           │              │ reads (select)
│  Delegan en:                     │              │
│   funding.py / candles.py /      │              ▼
│   open_interest.py /             │   ┌────────────────────────────────────┐
│   pairs.py                       │   │           src/main.py              │
└──────────────────────────────────┘   │   (bootstrap + asyncio.create_task)│
                                       │                                    │
                                       │  Levanta y orquesta:               │
                                       │   - Executor (execution/executor)  │
                                       │   - RiskManager (execution/risk/)  │
                                       │   - Portfolio (execution/portfolio)│
                                       │   - SignalScorer (ml/scorer)       │
                                       │   - 3 sensores (sensors/)          │
                                       │   - TelegramNotifier (utils/)      │
                                       │                                    │
                                       │  ┌──────────────────────────────┐  │
                                       │  │ src/loops/signal_loop.py     │  │
                                       │  │ (cada 1h)                    │  │
                                       │  │ → compute_funding_signals    │  │
                                       │  │   (signals/funding_rate/)    │  │
                                       │  │     ├ core.py (puro)         │  │
                                       │  │     ├ live.py (lee DB)       │  │
                                       │  │     └ backtest.py (DF in)    │  │
                                       │  │ → guarda en signal_rankings  │  │
                                       │  │ → evalúa sensores A/B/C      │  │
                                       │  │ → observe_frozen_pairs       │  │
                                       │  └──────────────────────────────┘  │
                                       │                │                   │
                                       │                ▼ cachea señales    │
                                       │  ┌──────────────────────────────┐  │
                                       │  │ src/loops/exit_loop.py       │  │
                                       │  │ (cada 2 min)                 │  │
                                       │  │ → executor.check_exits       │  │
                                       │  │   (precio real de Binance)   │  │
                                       │  │ → risk.can_open_trade()      │  │
                                       │  │   (los 7 chequeos del risk/) │  │
                                       │  │ → executor.open_position     │  │
                                       │  │ → portfolio.take_snapshot    │  │
                                       │  │ → daily_summary @ 00:00 UTC  │  │
                                       │  │   (loops/daily_summary.py)   │  │
                                       │  └──────────────────────────────┘  │
                                       └─────────────┬──────────────────────┘
                                                     │
              ┌──────────────────────────────────────┼──────────────────────┐
              │                                      │                      │
              ▼                                      ▼                      ▼
   ┌────────────────────────┐         ┌──────────────────────┐    ┌─────────────────┐
   │ src/utils/telegram.py  │         │   Grafana            │    │  Binance API    │
   │ - notify_trade_opened  │         │   (Docker, local)    │    │  (paper o live) │
   │ - notify_trade_closed  │         │   lee de DB vía SSH  │    │  ccxt async     │
   │ - notify_circuit_…     │         │   tunnel (5433→5432) │    └─────────────────┘
   │ - notify_pair_frozen   │         │   panels en          │
   │ - notify_daily_summary │         │   grafana/provision/ │
   │ - notify_macro_*       │         └──────────────────────┘
   └────────────────────────┘
              ▲
              │ usado también por
              │
   ┌────────────────────────┐         ┌───────────────────────────────┐
   │  tools/ops/healthcheck │         │  tools/ops/_common.py         │
   │  (cron horario VPS)    │         │  (utilidades compartidas:     │
   │  - chequea freshness   │         │   freshness, format_age,      │
   │  - alerta si vence     │         │   color, get_table_freshness) │
   │  - registra en         │         └───────────────────────────────┘
   │    healthcheck_alerts  │                       ▲
   └────────────────────────┘                       │ importan
                                                    │
                                       ┌────────────┴─────────────┐
                                       │  tools/ops/status.py     │
                                       │  (snapshot consolidado   │
                                       │   ad-hoc del bot)        │
                                       └──────────────────────────┘

  Configuración leída por todos: src/config.py
  ├─ config/user.yaml         (paper/live, DD, max_open)
  ├─ config/pairs.yaml        (whitelist, approved, blacklist, non_crypto)
  ├─ config/sweep_best.yaml   (P_long/P_short/SL/TP/holds — autoescrito por sweep, lo del bot vivo)
  ├─ config/sweep_grid.yaml   (grid + long_only — lo editás VOS para definir qué prueba el sweep)
  └─ config/infra.yaml        (DB host, fees, telegram, ML, data thresholds)

  DB layer compartido: src/db.py (psycopg AsyncConnectionPool, dict_row)
  Pairs registry: src/pairs.py (lee pairs.yaml, fuente única)
  Shutdown coordinator: src/shutdown.py (lee archivo STOP en raíz)

  Backtests / análisis (offline, no afectan al bot vivo):
  ├─ tools/periodic/sweep.py       (grid search + walk-forward; lee config/sweep_grid.yaml)
  ├─ tools/periodic/discovery.py   (descubrimiento trimestral de pares)
  ├─ tools/analysis/monte_carlo.py (bootstrap del backtest)
  ├─ tools/analysis/pair_ranking.py (ranking bull/bear por par)
  └─ tools/analysis/backtest_single.py (sandbox con flags CLI)
```

\
#### Flujo de un trade desde señal hasta cierre

```
1. [Signal Loop, hora HH:00]
   ├── Lee funding_rates de los 8 pares de la whitelist
   ├── Calcula cumulative funding (suma de últimos 3 readings = 24h)
   ├── Calcula percentiles globales P15 / P97
   ├── Si cumulative < P15 → señal LONG, strength = (15 - global_pct)
   │   Si cumulative > P97 → señal SHORT, strength = (global_pct - 97)
   ├── Guarda en tabla `signals` y en `signal_rankings`
   └── Cachea las señales activas ordenadas por strength descendente

2. [Exit Loop, cada 2 minutos]
   ├── Para cada posición abierta:
   │   ├── Pide precio real-time de Binance (no cache)
   │   ├── ¿Tocó SL? → cierra al precio de SL (simula stop order)
   │   ├── ¿Tocó TP? → cierra al precio de TP (simula limit order)
   │   ├── ¿Pasó max_hold_hours (24h)? → cierra al precio actual
   │   └── ¿No min_hold_hours alcanzados (8h)? → no cierra todavía
   │
   ├── Si hay slot libre (max_open_positions = 3):
   │   ├── Toma la primera señal cacheada (mayor strength)
   │   ├── Verifica risk checks (ver paquete src/execution/risk/):
   │   │   1. Circuit breaker inactivo
   │   │   2. Par no freezeado (frozen_pairs)
   │   │   3. Slots disponibles
   │   │   4. No hay posición duplicada en ese símbolo
   │   │   5. Liquidez OK (volumen 24h ≥ $20M)
   │   │   6. Daily drawdown bajo threshold
   │   │   7. Total drawdown bajo threshold
   │   └── Abre posición: stake = min(cash / slots_libres, 30% del equity)
   │       (max_open=3, cap 30% por posición = 90% exposición máx, 10% reserva)
   │
   └── Si es medianoche UTC: envía resumen diario por Telegram

3. [Cuando un trade cierra]
   ├── Calcula PnL bruto y neto de fees
   ├── Actualiza `trades.exit_time, exit_price, pnl_usd, pnl_pct`
   ├── Devuelve stake + PnL al cash del portfolio
   ├── Toma snapshot en `portfolio_snapshots` (equity, cash, drawdown)
   ├── Notifica por Telegram (close)
   └── Si fue 5° SL consecutivo en el mismo par sin TP/time intermedio:
       └── Freeze el par (insert en `frozen_pairs`)
           El par queda freezeado mínimo 24h. Se descongela cuando:
           - precio recuperó +10% desde el mínimo, Y
           - funding volvió a zona neutral (P15-P85), Y
           - volumen 24h > $20M
```

#### Componentes clave del código

| Archivo / Paquete | Responsabilidad | Cuándo se ejecuta |
|---|---|---|
| `src/collector/main.py` | Recolección de datos de Binance (orquesta 5 sub-loops) | Continuamente (task asyncio) |
| `src/main.py` | Bootstrap, levanta loops + sensores + executor + risk | Al arrancar |
| `src/loops/signal_loop.py` | Genera señales y las cachea ordenadas por strength | Cada 1h |
| `src/loops/exit_loop.py` | Chequea SL/TP/time y llena slots libres | Cada 2 min |
| `src/loops/daily_summary.py` | Construye el resumen diario por Telegram | Medianoche UTC |
| `src/signals/funding_rate/` (paquete: core/live/backtest) | Calcula señales de funding rate | Llamado por signal_loop |
| `src/execution/executor.py` | Abre/cierra trades, simula con precios reales | En cada ciclo del exit loop |
| `src/execution/portfolio.py` | Mantiene equity, cash, snapshots | Después de cada cierre + cada 30 min |
| `src/execution/risk/` (paquete: circuit_breaker/frozen_pairs/liquidity/risk_checks) | Risk gates antes de abrir, circuit breaker, freeze de pares | Antes de cada apertura + cada signal cycle |
| `src/sensors/` (macro_detector/btc_regime/macro_calendar) | Sensores informativos de contexto macro (alertan, NO actúan) | Al final de cada signal cycle |
| `src/utils/telegram.py` | Envía alertas push | En eventos clave |
| `tools/ops/healthcheck.py` | Verifica freshness de tablas críticas, alerta si data está vieja | Cron horario en el VPS (independiente del bot) |

#### Decisiones de diseño que vale recordar

- **Dos loops concurrentes** (no uno secuencial): el signal loop genera señales cada 1h, el exit loop chequea exits cada 2 min. Antes de este diseño los SL se ejecutaban tarde (al precio de mercado, no al precio del SL). Hoy se ejecutan al precio del nivel.
- **Paper = Live** en términos de precios: en paper trading el bot abre conexión read-only a Binance para obtener precios idénticos a los que usaría en live. No usa precios de DB.
- **Cash reconstruido desde DB al iniciar**: al arrancar el bot, recalcula el cash actual = `initial_balance + sum(PnL cerrados) - stakes abiertos`. No depende de snapshots stale.
- **No reemplaza posiciones abiertas**: una vez abierto, el trade vive hasta SL/TP/time. No se cierra para reabrir con una señal "mejor".

## 6. Invariantes

| Invariante | Quién lo garantiza |
|---|---|
| Lo que reciben las carteras 1 y 2 no cambia una coma (EXP-04); la 5 y la 6 tampoco | Huellas en `tests/test_llm_cortos.py` y `tests/test_llm_apalancado.py`. **Si fallan, no se actualiza la huella** |
| Si se toca la consigna de una cartera de DeepSeek, se tocan las dos y el contador vuelve a cero | Excepción E3 de [`RULES.md`](RULES.md) |
| Nunca hay dos estrategias activas a la vez | `src/main.py` aborta |
| Efectivo, tenencias y pico se derivan de las tablas de órdenes, no de la memoria | `portfolio.py` de cada estrategia; `kill -9` probado (§8) |
| El ciclo no opera si falta el precio de un símbolo | trend: F1-E (§8) |
| Los parámetros del trend viven en `src/trend/core.py` y se cambian solo con el replay | Excepción E1 de [`RULES.md`](RULES.md) |
| Medir nunca rompe lo medido | `src/utils/metricas.py` ([decisión 0008](decisions/0008-slos-en-postgres-no-prometheus.md)) |
| Ningún error se traga en silencio (fuera de `metricas.py`) | Regla; el collector zombie es el porqué |
| Toda herramienta que simule algo se ata a lo validado con un test | Mandamiento 13 de [`RULES.md`](RULES.md) |
| El collector solo recolecta la whitelist | [decisión 0007](decisions/0007-collector-solo-whitelist.md) |

## 7. Configuración, infraestructura y secretos

- **VPS (producción)**: DigitalOcean droplet ($VPS_HOST), user `$VPS_USER`, repo en `$VPS_DIR/`
  - Servicio systemd: `alpha-bot.service` (se controla con `sudo systemctl start/stop/restart alpha-bot`)
  - PostgreSQL local en el VPS (DB principal, donde corre el bot 24/7)
  - Deploy: SCP desde Windows (no hay git en el VPS). Después `sudo systemctl restart alpha-bot`
- **PC local (desarrollo + visualización)**:
  - PostgreSQL local en Windows (puerto 5432)
  - Túnel SSH para espejo de DB del VPS: `vps_tunnel.ps1` (mapea VPS:5432 → localhost:5433)
  - Docker: Grafana (3010 lo que corre, 3011-3013 archivados) y pgAdmin (5050). El 3000 NO es
    Grafana: lo usa `open-webui`, que no es de este proyecto.
  - Grafana apunta a la DB del VPS vía túnel (puerto 5433) para ver datos en tiempo real
- **Telegram bot**: (nombre del bot en `docs/private/INFRA.md`) — alertas push al celular del usuario
- **TradingView**: se usa aparte en pestaña del navegador, no hay integración

Capas de configuración: `config/user.yaml` (lo que edita el autor), `config/infra.yaml`
(infraestructura), `config/pairs.yaml` (whitelist), `config/sweep_best.yaml` (autogenerado), y
`.env` (secretos, ignorado; plantilla en `.env.example`). Lo pre-registrado del trader **no** está
en YAML, a propósito (E3).

**Revisión de seguridad del 21/11/2026:**

Revisado empíricamente (git, disco, VPS, puertos de la PC), sin imprimir secretos.
**Bien**: las claves viven solo en `.env` (ignorado); ningún archivo commiteado tiene
un valor del `.env`; la de DeepSeek nunca pasó por git. VPS: `.env` 600, SSH solo con
clave y sin root, sudo restringido al servicio, solo el 22 abierto, Postgres en
localhost, actualizaciones automáticas prendidas. La 2da clave SSH (`ml-notificador-pc`)
es de otro proyecto y está restringida a un comando fijo.

**Arreglado ese día**: Grafana y pgAdmin publicados solo en `127.0.0.1` y Grafana fijo
en 12.4.2 en las cuatro cajas (`dc02da3`; un test exige el `127.0.0.1`); placeholder en
`.env.example` (`27d5082`); todos los dumps del VPS a 600 y los nuevos de
`backup_vps.ps1` nacen 600; el hook de pre-commit (ver arriba, `d7a0fe7`).

## 8. Riesgos y mitigaciones

### 8.1 Infraestructura de calidad (09/09/2026)

Tras evaluar el proyecto con honestidad (método de investigación 85/100,
ingeniería 50/100), se cerró la brecha. **Lo que hay que saber para trabajar acá:**

- **Los tests corren solos antes de cada commit.** `scripts/hooks/pre-commit`
  ejecuta la suite y **aborta el commit si algo falla**. Se activa una vez por
  clon con `scripts/instalar_hooks.bat`. Para saltearlo en una emergencia:
  `git commit --no-verify` (si lo usás seguido, el problema no es el hook).
  **Ojo: del 09/09 al 21/11/2026 NO abortó nunca** (`if ! pytest | tail` mira
  el código de `tail`). Arreglado en `d7a0fe7`; `test_hook_precommit.py` lo ata.
  Los commits de ese período pasaron sin freno real.
- **`ruff` y `mypy`** configurados en `pyproject.toml`, con el listón donde
  atrapa bugs y no donde genera ruido. `src/trend` y `src/trend_main.py` —lo que
  corre— están **limpios de mypy**. El linter avisa en el hook pero no bloquea.
- **Un solo motor de simulación**: `tools/analysis/simlab.py`. Reemplazó cuatro
  copias. `patio_de_recreo/lab.py` queda **intacto a propósito** como referencia
  congelada de lo que validó el trend, y `tests/test_simlab_paridad.py` verifica
  que el canónico no se le despegue.
- **`db.fetch_required()`** para queries que garantizan una fila (agregaciones,
  `INSERT ... RETURNING`). Antes se indexaba `fetch_one()` de una y una conexión
  caída reventaba con `NoneType is not subscriptable` a veinte líneas del
  problema real.
- **`tools/ops/verificar_backup.py`**: restaura un backup DE VERDAD en una base
  temporal y verifica que tenga las tablas y los datos. Corrido el 09/09 sobre el
  backup del 05/09: **sirve** (24 tablas, 774.027 velas, 15s). Era la primera vez
  que se comprobaba.
- **`scripts/deploy_vps.ps1`**: deploy en 7 pasos que aborta en el primero que
  falle (tests → respaldo remoto → subir → verificar imports → restart →
  confirmar que quedó activo), con el comando de rollback impreso en cada salida
  por error. Tiene `-DryRun`.
- **Mandamiento 13** en [`RULES.md`](RULES.md): *toda herramienta que simule algo se
  ata a lo validado con un test*. Es la lección de los seis bugs escrita como
  regla, con la tabla de las seis apariciones.
- **Tests E2E contra PostgreSQL de verdad** (`tests/e2e/`). Base
  efímera creada y destruida por el `conftest.py`, con un candado que se niega a
  tocar cualquier base cuyo nombre no termine en `_e2e_efimera` — y a la base
  real aunque el nombre coincidiera. Corren con **`pytest -m e2e`**: están
  excluidos por defecto (`pytest.ini`) para que el hook siga en ~4 segundos.
  **El primero encontró un bug de producción**: `alembic upgrade head` fallaba
  desde cero (`strength_pct` la creaba el `schema.sql` y la volvía a crear la
  migración `d3e4f5a6b7c8`). El proyecto no se podía reconstruir desde cero y
  nadie lo sabía, porque el setup histórico usó `alembic stamp`.

La cantidad de tests no se escribe acá: `.venv/Scripts/python.exe -m pytest --collect-only -q`.

### 8.2 Observabilidad: los cuatro SLOs (09/09/2026)

**[`slos.md`](slos.md) es la fuente.** Cada umbral sale de un incidente real o de una
consecuencia medida; si un número no puede decir de dónde salió, no es un SLO
sino una superstición.

| SLO | Umbral | De dónde sale |
|---|---|---|
| 1 · Decide todos los días | alerta a las **26h** | peor intervalo real 24h 16s sobre 47 decisiones. Un día de demora se come un cuarto del resultado anual |
| 2 · Velas frescas | alerta a las **3h** | peor gap real 1,93h. El collector zombie estuvo 42 días congelado |
| 3 · Memoria | **600 MB** promedio de 6h | 30 muertes por OOM en 54 días, VPS de 961 MB |
| 4 · Binance responde | **5%** de fallas en 24h | el único NO calibrado contra un incidente propio (no hubo ninguno). Umbral de arranque |

**Cómo está montado, y por qué así:**

- **`src/utils/metricas.py`** registra las muestras en la tabla `slo_samples`
  (migración `a6b7c8d9e0f1`). **Postgres y no Prometheus**, decidido por costo de
  mantenimiento y no por potencia: el bot genera ~30 muestras diarias, Grafana ya
  está conectado, y Prometheus sería otro proceso que puede caerse en un VPS de
  961 MB.
- **La regla del módulo es "medir nunca puede romper lo medido"**: todo va
  envuelto en `try/except` que traga y loguea en DEBUG. Es el **único** lugar del
  proyecto donde tragar una excepción es correcto — en cualquier otro es la bomba
  que costó 42 días con el collector zombie. `tests/health/test_metricas.py` lo garantiza.
- **Las alertas van por el healthcheck** que ya corría por cron (`tools/ops/`),
  con el cooldown de 12h que ya existía. Cada umbral pide además una **ventana**
  (un pico no alerta, un problema sostenido sí) y un **mínimo de muestras** (sin
  eso, "1 error de 3 llamadas" es un 33% de fallas y una alerta boba).
- **Si la tabla no existe, los chequeos se saltean** en vez de alertar: alertar
  porque falta la migración es alertar sobre el instrumento, no sobre el bot.
- **Dos paneles nuevos** en el tablero del trend (`localhost:3010`): la tabla de
  los cuatro SLOs y la memoria contra el techo del VPS.

**✅ Deployado el 10/09/2026**, verificado contra el VPS y no contra el
script: `alembic` en `a6b7c8d9e0f1` (head), `slo_samples` recibiendo las cuatro
métricas, healthcheck **9/9 OK**, cron en pie. Los SLO-3 y SLO-4 arrancan en
"sin datos, skip" hasta juntar 3 muestras de memoria (~3h) y 20 llamadas a
Binance (~10h) — eso es la instrumentación funcionando, no una falla.

**El deploy encontró dos defectos en el script que se estrenaba** (`24846a2`):
el paso que verifica los imports **nunca podía pasar** (comillas rotas al
atravesar PowerShell → el shell remoto → Python), así que abortaba los deploys
*sanos*; y `tools/ops/` no se subía, aunque corre por cron allá. Los dos
arreglados. La lección: **un chequeo que falla sobre lo bueno se desactiva
solo**, porque el operador aprende a saltearlo.

**Cuándo esto NO alcanza**: los SLOs miden que el bot *haga lo que dice hacer*,
no que gane plata ni que la estrategia sirva. Si mañana alguien cambia la media
móvil de 200 a 20 días, los cuatro siguen en verde. Contra eso está
`trend_replay.py` y el Mandamiento 13, no el tablero.

### 8.3 Resiliencia: cómo falla el bot y qué se hizo (10/09/2026)

**Expediente: `reports/plan_resiliencia_20260910.md`.** Seis fases midiendo dónde se
rompe el camino que mueve plata. Lo que hay que saber para trabajar acá:

- **La contabilidad sobrevive que maten el proceso.** Verificado con un `kill -9` real
  en el VPS: vuelve en **30,3 segundos** y el efectivo, las tenencias y el pico quedan
  idénticos al último decimal. No es suerte — es que todo se deriva de `trend_trades`
  en vez de guardarse en memoria, que es justo lo que el carry no hacía.
- **El ciclo no opera si falta el precio de UN símbolo** (F1-E). Antes seguía adelante
  y las órdenes salían **invertidas**: con el precio de ETH ausente vendía BTC y
  compraba más ETH del que ya tenía, porque `current_weights` usa `prices.get(s, 0.0)`.
  Es el mismo criterio que `MAX_STALENESS_DAYS`: si no se sabe cuánto vale la cartera,
  no se opera.
- **Operar y registrar tienen criterios DISTINTOS, a propósito.** El ciclo diario exige
  todos los precios; el snapshot horario registra con los que haya y avisa que el
  número es parcial. Un snapshot que falta es un hueco en el historial de picos; una
  orden equivocada es plata.
- **`execute_order` valida el precio donde hace la división** (F1-D), no en el llamador.
- **`reconciliar_con_el_exchange()`** corre al arrancar (solo en live) y avisa por
  Telegram si la base y Binance no coinciden. **Es un detector, no un arreglo**: no hay
  forma de atar una orden en un exchange ajeno con una fila en la base.

**Dos cosas quedaron abiertas con su razón escrita**, y las dos son para cuando entre
dinero real: F1-A (arriba) y **F5-A: cada reinicio dispara una decisión extra**, porque
`run_trend_loop` arranca con `ultimo_dia = None`. Medido: 6 de 35 días con decisión
repetida, 5 de ellos sin emitir una sola orden. Arreglarlo cambia *cuándo* opera el bot
y exige re-verificar la paridad con cuidado.

**Cuándo esto NO alcanza**: nada de esto dice que la estrategia sirva. Un bot
perfectamente resiliente puede seguir una estrategia que pierde. Para eso está el
replay y los seis años de backtest, no los tests de resiliencia.

**Estado de las herramientas** (10/09/2026): **ruff en cero** y **mypy limpio en los 62
archivos** — antes eran 43 y 6, y los de mypy eran bugs latentes reales, no ruido. Las
14 excepciones que quedan están en `pyproject.toml` **cada una con su motivo escrito**:
un `ignore` sin razón es peor que el aviso, porque a los seis meses nadie sabe si
todavía aplica.

### 8.4 Cómo se encuentran los errores

Ver [`postmortems/SINTESIS.md`](postmortems/SINTESIS.md): ninguno de los incidentes documentados lo
encontró un test. Los tests previenen regresiones; los errores se encuentran ejecutando lo que se
asume, comparando contra fuentes externas y midiendo en otro momento.

## 9. Puntos de extensión

- **Una estrategia nueva**: módulo propio en `src/<estrategia>/` (`core.py` puro + loop +
  portfolio), entry point `src/<estrategia>_main.py`, sección `enabled` en `config/user.yaml` y
  rama en el selector de `src/main.py`. Tablas propias por migración. Antes de proponer una, leer
  `afuera/CIERRE_AGENTES.md`: casi todo ya se probó.
- **Pasar a real**: el trend tiene el camino live escrito (API keys spot + `paper_trading.enabled:
  false`); falta lo de F1-A y F5-A (§8.3). El trader DeepSeek no va a real por estos experimentos.
- **Una cartera nueva del trader**: requiere pre-registro firmado antes de arrancar y que las
  huellas de las existentes no cambien.

## 10. Lo que este documento NO cubre

- Si alguna estrategia sirve: eso lo deciden los pre-registros y sus veredictos.
- Cómo se opera día a día: [`MANUAL.md`](MANUAL.md).
- El estado y los números de hoy: [`ROADMAP.md`](ROADMAP.md) y el tablero.
- La narrativa completa para el autor: `guia_alpha_bot.tex`.
