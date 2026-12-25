# Alpha Bot — guía para Claude

> **Para:** IA y quien mantiene · **Clase:** VIVO · **Revisado:** 03/12/2026
> Este archivo **apunta, no copia**. Las reglas universales están en
> [engineering-principles](https://github.com/Benicere/engineering-principles); acá va solo lo propio de este proyecto. El estado, las decisiones y los casos
> de estudio que antes vivían acá se movieron el 03/12/2026 a `docs/` (tabla de abajo).

> ⚠️ **Cada cambio se commitea.** Git local, sin remoto (`git init` del 08/06/2026). Después de
> cualquier modificación (código, config, docs, deploy al VPS), un commit local descriptivo, en
> español, con los archivos por nombre. Si no se commitea, no existe.

## Qué es

**Tipo de proyecto: bot / CLI en Python que corre solo** (arquetipo bot, servicio en un VPS).
Bot de trading sobre Binance y Yahoo Finance, **en paper: nunca operó con dinero real**. Hoy corre
el trader DeepSeek (EXP-04/05/06: un LLM decide una vez por día cuánto tener de 7 activos, contra
carteras de control). Antes corrieron, y quedaron apagadas pero no borradas, el trend following,
el carry delta-neutral y la estrategia de funding original. Vidriera: [`README.md`](README.md).

## Leer antes de tocar

| Doc | Cuándo leerlo |
|---|---|
| [`docs/ROADMAP.md`](docs/ROADMAP.md) | **Siempre, al empezar.** Arriba está el Estado (qué corre, desde cuándo, qué falta deployar); después, lo pendiente y lo hecho |
| [`docs/RULES.md`](docs/RULES.md) | Antes de tocar `src/`. Los 13 mandamientos, **vinculantes**, y las excepciones E1-E3. El 13: *toda herramienta que simule algo se ata a lo validado con un test* |
| [`docs/ARCHITECTURE.md`](docs/ARCHITECTURE.md) | Antes de cambiar un flujo, una tabla o un componente |
| [`docs/MANUAL.md`](docs/MANUAL.md) | Para **hacer** algo: levantar, desplegar, recuperar, queries, troubleshooting |
| [`docs/decisions/`](docs/decisions/) | Antes de re-litigar algo (cooldown, freeze, umbrales, whitelist, Prometheus) |
| [`docs/postmortems/`](docs/postmortems/) | Antes de proponer "más tests para encontrar bugs": leer `SINTESIS.md` |
| [`docs/slos.md`](docs/slos.md) | Antes de tocar un umbral de alerta: cada número dice de dónde salió |
| [`docs/ARCHIVED_STRATEGIES.md`](docs/ARCHIVED_STRATEGIES.md) | Si te preguntan por el bot de funding (parámetros, whitelist, features, criterios viejos) |
| Tu `memory/MEMORY.md` | Solo preferencias y feedback; los hechos del proyecto van al repo |

### Antes de proponer una estrategia nueva

El proyecto probó ~1.700 configuraciones entre cripto y mercados tradicionales; casi todo murió,
con la causa escrita. Es muy probable que tu idea ya esté:

| Dónde | Qué se probó |
|---|---|
| `patio_de_recreo/HALLAZGO.md` | 84 corridas de 9 mecánicas en cripto. Sobrevivió el trend |
| `Alternativas/` + `reports/experimentos/` | Carry, arbitraje entre exchanges, basis, cascadas, momentum |
| **`afuera/CIERRE_AGENTES.md`** | Fuera de cripto: volatilidad, acciones, pares, macro, cripto+tradicional |
| `afuera/EXPLORACION_LIBRE.md` | ~1.600 corridas: reversión, long-short, breakout, ensembles, VIX |
| `reports/experimentos/04..06_*.md` | **En curso**: el trader DeepSeek. Lo pre-registrado no se renegocia |

Estos documentos son **históricos y no se tocan**: varios son criterios de muerte firmados antes
de ver un resultado, y ahí está su valor.

## Stack y comandos

Python 3.13 (venv en `.venv/`), PostgreSQL 18 con psycopg3, ccxt, Alembic, pytest, Grafana y
pgAdmin en Docker, systemd en un droplet de DigitalOcean. Windows en la PC.

```bash
# Suite (sin los e2e; es lo que corre el hook de pre-commit). La cantidad la dice pytest.
.venv/Scripts/python.exe -m pytest
# Los e2e (base efímera en el Postgres local, nunca la real):
.venv/Scripts/python.exe -m pytest -m e2e
# Lint (informativo en el hook):
.venv/Scripts/python.exe -m ruff check src/ tools/

# Contra el VPS ($VPS y $VPS_DIR: ver docs/private/INFRA.md; $VPS = VPS_SSH_HOST del .env)
ssh $VPS "cd $VPS_DIR && .venv/bin/python -m tools.ops.status"             # estado en una pantalla
ssh $VPS "cd $VPS_DIR && .venv/bin/python -m tools.ops.healthcheck --report"
ssh $VPS "cd $VPS_DIR && .venv/bin/python -m tools.ops.deepseek"           # clave y saldo, no gasta
```

- **Hook de pre-commit** (`scripts/hooks/pre-commit`, se activa con `scripts/instalar_hooks.bat`):
  corre la suite y **aborta el commit si falla**. Del 09/09 al 21/11/2026 no abortaba nunca
  (`pytest | tail` devuelve el código de `tail`); `tests/health/test_hook_precommit.py` lo ata.
- **Deploy**: solo `scripts/deploy_vps.ps1` (7 pasos con rollback, `-DryRun`), fuera de
  16:00-17:30 de Nueva York. Detalle en `docs/MANUAL.md` §6.

## Reglas duras de este proyecto

1. **No deployar al VPS sin aviso explícito del autor.** Tocar producción cambia el experimento.
2. **No tocar lo pre-registrado del trader** (parámetros de `src/llm_trader/core.py`, texto de
   `consigna.py`) sin decisión del autor. Si se toca la consigna de una cartera de DeepSeek, se
   tocan las dos y el contador vuelve a cero (E3). Un refactor que no cambia el texto se verifica
   con un diff de lo que ve el modelo. **Si falla una huella (`test_llm_cortos.py`,
   `test_llm_apalancado.py`), no se actualiza la huella: se arregla el código.**
3. **No tocar los parámetros de `src/trend/core.py` sin re-correr `tools/analysis/trend_replay.py`**
   (E1): si no, el bot deja de ser la estrategia validada.
4. **No tocar `config/sweep_best.yaml` ni la whitelist (`config/pairs.yaml`) sin aprobación.**
5. **No crear capas de abstracción** (clases base, factories, registries) sin aprobar con el autor.
   Mandamiento 8.
6. **Nunca pedir una clave por el chat.** Van en el `.env`; la de DeepSeek viaja al VPS con
   `scripts/cargar_clave_deepseek.bat`, el token de Telegram con `scripts/cargar_token_telegram.bat`.
7. **No compilar el `.tex` proactivamente**; solo si el autor lo pide. Antes de tocarlo, backup
   `.bak`. Para cambios grandes en archivos grandes (reordenar el `.tex`,
   refactors masivos): script parseador en `scripts/tmp_*.py`, validar y borrarlo después.
8. **Los "siete lineamientos" de DeepSeek (guía, `sec:trader-deepseek-lineamientos`) no son reglas
   del bot: no van a la consigna.**
9. **Un lanzador que no pudo levantar algo lo dice y sale con error.** Los `.ps1` van en ASCII
   (PowerShell 5 los lee como ANSI; `test_manual_levantar.py` lo exige).
10. **Si cambiás un script, un puerto o un servicio, actualizá `docs/MANUAL.md` §1 en el mismo
    commit**: `tests/health/test_manual_levantar.py` verifica que lo que nombra el manual exista.

### Excepciones declaradas (a las reglas de standards)

| Regla | Qué no se cumple | Por qué |
|---|---|---|
| 8 · ningún error se traga | `src/utils/metricas.py` traga excepciones y las loguea en DEBUG | "Medir nunca puede romper lo medido": un fallo de la métrica no puede tirar el bot ([decisión 0008](docs/decisions/0008-slos-en-postgres-no-prometheus.md)). Es el único lugar |
| 9 · el CI corre lo mismo que local | El repo privado no tiene CI | No hay remoto (repo privado y local): el hook de pre-commit corre la misma suite antes de cada commit. El espejo público (`Benicere/alpha-bot`, desde el 24/12/2026, sin historial) corre `.github/workflows/tests.yml` en Linux y Windows |
| 7 · todo borde valida con un esquema | No hay Pydantic: la respuesta de DeepSeek la valida `core.py` a mano, el `.env` y las APIs no pasan por un esquema | Lo pre-registrado vive en `core.py` y no se toca durante el experimento (E3); cambiar el validador de la respuesta es cambiar el experimento. Revisar después del veredicto (01/05/2027) |
| 13 · idioma por capa | Código, tests y commits en español | Proyecto privado (DECISIONES §1: español aceptable). `README.md` en inglés y su espejo `README.es.md` |
| 1 · un dato en un solo lugar | Queda una copia del catálogo de Binance en memoria (~112 MB) para pedir dos precios | Es el código que mide el experimento; se saca después del veredicto |
| Protocolo de docs: nombres de `docs/` | `docs/slos.md` y `docs/guia_alpha_bot.tex` conservan su nombre | Los citan `src/`, `tools/`, `migrations/` y el tablero de Grafana; renombrarlos obliga a tocar código desplegado en el VPS |

## Trampas (las más frecuentes)

- **`active` en systemd no dice nada.** El collector estuvo 42 días con 4 de 5 loops muertos y el
  proceso vivo → mirar la frescura de las tablas (`tools.ops.status`), no el proceso.
- **El primer número de RAM después de reiniciar miente.** Los 360/258 MB son picos de arranque;
  el sostenido baja solo en horas (`docs/slos.md`).
- **"La herramienta asume ≠ el bot hace"** pasó seis veces (SL del min_hold, funding predicho,
  SHORTs fantasma, universo del carry, vol targeting, `min_n`) → mandamiento 13.
- **Un panel de Grafana fuera de una pestaña no se ve** (formato v2beta1). Antes de tocar
  `grafana/llm/dashboards/llm.json`, leer `grafana/llm/README.md`; se recarga con
  `docker compose restart grafana-llm`. El 3000 no es Grafana (es `open-webui`, de otro proyecto).
- **Inferir el paso del tiempo sin mirar `date`**, explicar un cambio brusco sin preguntar si lo
  hizo el autor, y pasar hallazgos de subagentes sin verificarlos contra el código: los tres
  errores que más se repitieron en sesiones anteriores.
- **Referencias viejas en el código** (no se tocaron para no desalinear lo que corre en el VPS):
  "ARCHITECTURE.md E1/E3" y "Mandamiento N" → `docs/RULES.md`; "CLAUDE.md > caso de estudio" →
  `docs/postmortems/`; "CLAUDE.md > Infraestructura de calidad" → `docs/ARCHITECTURE.md` §8.1;
  "rechazada en CLAUDE.md" (engine.py, min_hold) → `docs/decisions/0001`; los casos de ARIA/SIREN/RIVER
  de `config/pairs.yaml` → `docs/postmortems/2026-04-14_colapso_de_aria.md`.

## Vocabulario del proyecto

| Lo que dice | Qué es | Dónde mirar |
|---|---|---|
| "el trader", "DeepSeek", "EXP-04" | 4 carteras de papel desde el 02/11/2026 | `src/llm_trader/`, `reports/experimentos/04_trader_deepseek.md` |
| "la cartera 5" / "la de cortos" | La 1 con permiso para vender en corto, desde 11/11 | `reports/experimentos/05_cartera_con_cortos.md` |
| "la cartera 6" / "la apalancada" / "el vigía" | La 5 con hasta 3x, desde 16/11 | `reports/experimentos/06_cartera_apalancada.md`, `vigia.py` |
| "el tablero" | Grafana de lo que corre, `localhost:3010` | `scripts/ver_tablero.bat` |
| "levantar todo" | Lo de la PC: túnel, Grafana, chat | `docs/MANUAL.md` §1, `scripts/levantar_todo.bat` |
| "la maqueta" / "el reino" / "el chat" | Maqueta 3D con chat a DeepSeek, solo en la PC | `docs/ARCHITECTURE.md` §3.3, `tools/reino/` |
| "Coherencia" | ¿DeepSeek hace lo que escribe? (cron diario) | `tools/ops/revisar_condiciones.py`, tabla `llm_condiciones` |
| "el trend" | Trend following BTC/ETH spot, 07/08–02/11, archivado | `src/trend/`, tablas `trend_*_87d`, tablero 3013 |
| "el collector zombie" | 42 días con el collector roto en silencio | `docs/postmortems/2026-04-15_collector_zombie.md` |
| "el sweep" / "el sweep estricto" | Grid search de la estrategia de funding / el walk-forward del 28/05 | `docs/ARCHIVED_STRATEGIES.md` |
| "la whitelist" | Los pares del collector (hoy BTC y ETH) | `config/pairs.yaml > whitelist` |
| "el bot vivo" | El bot en el VPS, en paper | `tools.ops.status` contra `$VPS` |

## La guía `.tex` y la documentación

**El autor lee la guía `docs/guia_alpha_bot.tex`**; los `.md` son para la IA y quien mantiene. Si
algo importante no llega al `.tex`, el autor no se entera. Disparadores de "actualizar el `.tex`":

1. Cualquier cambio de seguridad (permisos, sudo, dependencias, vulnerabilidades).
2. Cualquier cambio en cómo opera el autor (si antes hacía X y ahora Y).
3. Cualquier hallazgo de auditoría de severidad media o más, aunque se arregle solo.
4. Cualquier decisión de "no hacer X" que el autor podría querer revisar.
5. Cualquier número de referencia que cambie (PF, comisiones, configs).

Al cerrar una sesión grande: *¿si el autor abriera el `.tex` mañana, se enteraría de lo de hoy?*

`web/` es un sitio estático que cuenta la misma historia; no toca el bot y se puede borrar entero.

## Cuando cambiás algo, actualizá

| Cambió | Actualizar |
|---|---|
| Qué corre, qué falta deployar, un experimento arranca o termina | `docs/ROADMAP.md` > Estado (en la misma sesión) |
| Algo terminado o algo nuevo pendiente | `docs/ROADMAP.md` (lo hecho pasa a "Hecho" con fecha; no se borra) |
| Un flujo, una tabla, un componente | `docs/ARCHITECTURE.md` |
| Un script, un puerto, un servicio, cómo se opera | `docs/MANUAL.md` (el test lo exige para §1) |
| Una decisión técnica o de producto | `docs/decisions/NNNN-*.md` |
| Algo se rompió en producción | `docs/postmortems/` (formato en su README) |
| Un umbral de alerta | `docs/slos.md` (con de dónde sale) |
| `README.md` | `README.es.md` el mismo día, con la fecha de revisión |
| Algo que afecta al autor | también el `.tex` (ver arriba) |

## Qué entra en este archivo y qué no

**Entra**: reglas propias, trampas frecuentes, punteros. **No entra**: el estado (va en
`docs/ROADMAP.md`), la bitácora (`git log`), los datos del VPS (`docs/private/INFRA.md`), números
que cambian (cantidad de tests, capital: se miran con su comando), ni las preferencias generales
del autor (viven en su configuración global). Si algo no cuadra entre los docs y el código,
**el código manda**: actualizá el doc.
