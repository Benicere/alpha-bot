# Roadmap — Alpha Bot

> **Para:** quien mantiene + IA · **Clase:** VIVO (la sección "Hecho" y "Estados anteriores" son HISTÓRICAS) · **Revisado:** 12/12/2026
> **Responde:** ¿dónde estamos, qué sigue y qué se hizo?

> Lista priorizada de mejoras pendientes. Lo que NO está acá no se debe asumir como pendiente.
> Cuando una tarea se completa, se mueve a la sección "Hecho (referencia histórica)" abajo.

Cada tarea tiene:
- **Estado**: pendiente / en progreso / bloqueado / hecho
- **Prioridad**: alta / media / baja
- **Cuándo**: ahora / antes de live / cuando crezca el bot
- **Propuesto el**: fecha de cuándo se identificó
- **Por qué**: justificación
- **Cómo**: enfoque técnico

---

## Estado (al 12/12/2026)

> Movido de `CLAUDE.md` el 03/12/2026. **Esta sección se actualiza en cada sesión que cambie qué corre.** Los números que cambian solos (capital, órdenes) se miran en el tablero (`localhost:3010`) o con `tools.ops.status`, nunca acá.
> Nombres viejos que aparecen en este texto: `ARCHITECTURE.md` = [`docs/RULES.md`](RULES.md); `README.md` (el operativo) = [`docs/MANUAL.md`](MANUAL.md); `ROADMAP.md` = [`docs/ROADMAP.md`](ROADMAP.md); `README_SHOWCASE.md` = `README.md`; `docs/LEVANTAR_TODO.md` = `docs/MANUAL.md` §1.

El bot está en **Fase 4: Paper Trading**. Todavía NO opera con dinero real.

**>>> 🟢 ESTADO ACTUAL (actualizado 02/11/2026) — EL VPS CORRE EL TRADER DEEPSEEK (EXP-04) EN PAPER. LEER ESTO PRIMERO. <<<**
`src/llm_main.py` vía `llm_trader.enabled: true`. Un LLM (DeepSeek, `deepseek-flash`) decide una vez por día, a las **16:30 de Nueva York**, cuánto tener de 7 activos (BTC, ETH, SPY, QQQ, GLD, TLT, USO), en **4 carteras de papel de $1.000 que arrancan juntas**: (1) DeepSeek con internet (API Search/Fetch de la propia DeepSeek), (2) DeepSeek solo con precio, (3) comprar y esperar 1/7 cada uno, (4) al azar con la misma rotación que la 1. Cripto se ejecuta enseguida; los ETFs, al precio de apertura del día hábil siguiente. **Pre-registro: `reports/experimentos/04_trader_deepseek.md`** — el criterio principal son las predicciones de "sube mañana" de la cartera 1 a los 180 días; el capital NO decide nada, y ninguna cartera pasa a plata real por este experimento.

**🆕 Cartera 5 desde el 11/11/2026 (EXP-05): la 1 con permiso para vender en corto.** Pedido del autor ("que solo ponga capital cuando piensa que sube me parece incompleto"). Pesos de -1 a 1, suma en valor absoluto ≤ 100% (un corto de 30% ocupa tanto capital como una compra de 30%; sin eso, 100% comprado + 100% corto sería apalancamiento x2). Variante `deepseek_cortos` (`core.CON_CORTOS`, `core.CON_INTERNET`). **EXP-04 quedó intacto**: lo que reciben la 1 y la 2 no cambió una coma y `tests/test_llm_cortos.py` lo ata con una huella; **si ese test falla, no se actualiza la huella**. Arranca sola el día de su primera decisión, cuenta sus propios días (columna `dia`, no el timestamp) y no se fotografía antes. **Se compara contra la 1 desde el día en que arrancó la 5**, no desde el 02/11: gráfico "5 contra 1" en el tablero. Pre-registro: `reports/experimentos/05_cartera_con_cortos.md` (veredicto 10/05/2027; **sin firmar todavía**). Simplificación: no se cobra el costo de mantener el corto (préstamo del ETF ~0,3-1% anual, funding del perpetuo). Ninguna cartera pasa a plata real por esto. Prior honesto: si DeepSeek no tiene ventaja, los cortos restan, porque estos activos tienden a subir.

**🆕 Cartera 6 desde el 16/11/2026 (EXP-06): la 5 con apalancamiento hasta 3x.** Pedido del autor ("aplicar mecánicas de apalancamiento para ver cómo se comporta", con vigilancia segundo a segundo que no gaste la API de DeepSeek). Pesos de -3 a 3, suma en valor absoluto ≤ 3; **8% anual** sobre lo expuesto por encima del capital (tabla `llm_intereses`, cobrado hora por hora y antes de cada orden; el efectivo se reconstruye restándola); **liquidación si el capital cae debajo del 25% de lo expuesto** (con 3x alcanza un 11% en contra): cripto al precio de ese momento, ETFs en la apertura si la bolsa está cerrada, y la cartera queda en efectivo hasta su decisión siguiente. Parámetros en `core.py` (`APALANCAMIENTO_MAXIMO`, `MARGEN_MANTENIMIENTO`, `TASA_PRESTAMO_ANUAL`). **El vigía** (`src/llm_trader/vigia.py`) es una tarea del mismo proceso: WebSocket público de Binance (un precio por segundo de BTC y ETH) + Yahoo con los cinco ETFs en un pedido cada minuto con la bolsa abierta; margen en memoria, toca la base solo si liquida; el loop de 15 min repite el chequeo como red de seguridad. **No llama a DeepSeek.** Cada cartera tiene un `candado` (`asyncio.Lock`) para que liquidación y órdenes del día no se pisen. **Una liquidación es una fila de `llm_decisiones` con estado `liquidacion`** (sus órdenes y pendientes llevan ese id; no cuenta como fila del día ni como fallida), y **una cartera quebrada (`quebrada`) cuenta como ya decidida** (no se le pregunta a DeepSeek, el healthcheck no alerta). Con el margen debajo del mínimo, `operar` no deja agrandar nada (revisión 0001 del 16/11, antes del arranque). EXP-04 y EXP-05 intactos: `tests/test_llm_apalancado.py` ata la huella de la 5 (y la de la 1 y la 2); **si falla, no se actualiza la huella**. Se compara **contra la 5** desde que arrancó la 6; el criterio clave es si acierta más los días en que se expone más de 1,5x (¿sabe cuándo apostar fuerte?). Pre-registro: `reports/experimentos/06_cartera_apalancada.md` (**sin firmar**). Prior honesto: con 3x paga ~16% anual de interés sobre su capital; sin ventaja, pierde contra la 5. Ninguna cartera pasa a plata real por esto.

**Estado al 02/11/2026: ARRANCÓ** (verificado en la base del VPS, no de memoria). La clave se cargó esa noche con **`scripts/cargar_clave_deepseek.bat`** (copia la clave al VPS por stdin y le pregunta a DeepSeek si la acepta; saldo de la cuenta: **10 USD**) y **las cuatro carteras decidieron juntas a las 21:15 de NY (23:15 ART)**. Primera decisión: la 1 (internet) quedó 53% invertida y 47% en efectivo tras 7 búsquedas/lecturas ($0,022, 62 s); la 2 (solo precio) 84% invertida ($0,003); el azar ~100%; comprar y esperar 1/7 cada uno. **Costo del primer día: $0,026** (→ menos de $1/mes; tope `llm_trader.tope_mensual_usd: 5.0`). El bot relee `DEEPSEEK_API_KEY` del `.env` en cada vuelta (cada 15 min). **Veredicto: 01/05/2027** (180 días). **El pre-registro quedó firmado por el autor el 05/11/2026**: acepta el resultado, sea cual sea. La firma es posterior al arranque (ya había 28 predicciones resueltas, 14 de la cartera 1), pero los criterios son los commiteados antes de la primera decisión.

**Documentación al día el 02/11/2026**: la guía `.tex` (sección nueva `sec:trader-deepseek`, el trend pasado a archivado con su resultado y la corrección de comisión, y una docena de correcciones de cosas que habían quedado viejas), los tres README (técnico, `README.es.md`, `README_SHOWCASE.md`), `De_Claude_Para_Claude.md`, `docs/slos.md`, los índices de `tests/` y el sitio `web/` (era VI del trader; conteos derivados de los datos).

**Por qué paper y no backtest**: a un LLM no se le puede hacer backtest honesto, porque ya leyó el futuro en su entrenamiento. **Prior honesto**: lo más probable es que no le gane a comprar y esperar; el diseño solo detecta una ventaja grande (≥55% de aciertos), no el 51% de López-Lira.

**Dónde está todo**: `src/llm_trader/` (core puro, consigna, cerebro=DeepSeek, mercado=Binance+Yahoo, portfolio, ejecucion, ciclo, loop); tablas `llm_*` (migración `b7c8d9e0f1a2`); tablero `localhost:3010` **por pestañas** desde el 14/11/2026 (formato v2beta1 de Grafana, versión fija 12.4.2; antes de tocar `grafana/llm/dashboards/llm.json` leer `grafana/llm/README.md`: un panel que no está en ninguna pestaña no se ve, y los cambios se cargan con `docker compose restart grafana-llm`; cada cartera tiene color fijo —la 6 es amarilla— y un test lo exige; la pestaña ¿Acierta? se rehízo el 18/11 con la columna "Diciendo siempre lo mismo", una vara con hindsight que NO es parte del pre-registro); `tools.ops.status`, `tools.ops.healthcheck`, `tools.ops.deepseek` (clave y saldo) y el resumen semanal ya entienden la estrategia nueva. Lo pre-registrado vive en `core.py` (ARCHITECTURE.md **E3**). **Si se toca la consigna de una cartera de DeepSeek, se tocan las dos y el contador vuelve a cero.**

**Tablero "Precios" (21/11/2026)**: `localhost:3010/d/precios` (link arriba del tablero de las carteras) muestra precio y velas de cualquier activo de Yahoo Finance, elegido por menús (Tipo → Activo por su nombre; "Otro" para escribir un símbolo), con el rango del selector de Grafana y la vela ajustada sola a lo que Yahoo da para ese rango. **No es parte del experimento y no toca el bot**: no usa la base, le pide a Yahoo desde la PC. Usa el plugin **Infinity**, versión fija, instalado en segundo plano (`GF_PLUGINS_PREINSTALL`; con `_SYNC`, sin internet y con el volumen vacío, el 3010 entero no arranca: probado). Fuente `grafana/llm/datasources/yahoo.yml` (solo puede hablar con Yahoo); detalle en `grafana/llm/README.md`; lo ata `tests/health/test_tablero_precios.py`.

**Memoria (18/11/2026)**: el bot ocupaba ~360 MB, y ~235 eran **dos copias del catálogo de Binance** (4.726 mercados, ~112 MB cada una): una de la conexión del trader y otra de la del collector. Desde el 18/11 el collector usa el del trader (`run_collector(catalogo_de=mercado.binance)`, función de ccxt `set_markets_from_exchange`); probado en el VPS que el funding y las velas salen idénticos. Recién deployado: 258 MB. **Ojo (verificado el 19/11 con `slo_samples`)**: 360 y 258 son PICOS de arranque. Después de cada reinicio el RSS baja solo (el 16/11 arrancó en 364 y ~22 h después estaba en 70; mismo efecto que en septiembre, `docs/slos.md`). Lo que bajó el cambio es el pico (que es lo que mata); el sostenido de la versión nueva todavía no se vio (al 19/11, 20 h quieta en 253). El camino de precios del trader no cambió. La copia que queda (~112 MB para pedir dos precios) se saca solo después del veredicto, porque ese sí es el código que mide el experimento. Lo que ocupa un proceso de Python lo deciden las bibliotecas que carga, no las cuentas que hace.

**Coherencia y lineamientos (21/11/2026)**: pestaña nueva "Coherencia" en el 3010 con dos preguntas que se contestan solas con los días: (1) ¿sus probabilidades son tímidas o atrevidas, y cambian con el tiempo? (SQL puro sobre `llm_predicciones`; al 21/11 la 1 era tímida: dice 45% y sube 28%, nunca sale de 38-60%, Brier igual al de repetir la proporción del período); (2) **¿hace lo que escribe?** `tools/ops/revisar_condiciones.py` (I/O) + `tools/ops/condiciones.py` (puro) corren por cron diario 23:10 UTC en el VPS: para cada predicción con siguiente sobre el mismo activo, un revisor (DeepSeek, otra conversación) juzga si el "cambiaría si" se cumplió **sin ver qué hizo la cartera**, y el código decide si actuó (umbral 1 punto). Tabla `llm_condiciones` (migración `d9e0f1a2b3c4`), **que ninguna cartera lee**: EXP-04/05/06 intactos. Misma cuenta que el experimento → tope propio US$ 1/mes (contado en `llm_condiciones`, no en el tope de $5) y piso de saldo US$ 5. Si el revisor no contesta queda "no_se_sabe" con el motivo (si se reintentara, la decisión trabada, por ser la más vieja, se comería el tope). `MAX_TOKENS` = el del trader: con 4.000 se quedaba razonando sin contestar. Primer caso: el 17/11 la 1 escribió "si el oro pierde 3.800 compro más", perdió 3.800 y recortó (hizo lo contrario). **Los siete lineamientos de experiencia** (de The Devil's Plan T3E4: DeepSeek conoce los conceptos, lo que no tiene es la vuelta; lo público ya no paga; la historia que explica todo; correlación falsa; la marea; razón tarde; verificar) están en la guía, `sec:trader-deepseek-lineamientos`. **No son reglas del bot. No los metas en la consigna**: es la consigna de la 1 y la 2, y además es "tené más cuidado". La cartera 7 (la 1 + su historial) se descartó por ahora: con 15 días bajistas aprendería "todo baja". Ese día no se leyeron enteras las ~4.400 líneas de la guía (no alcanzó el contexto); se leyó entera la sección del trader, que es donde se escribió.

**Revisión 0001 del 01/12/2026** (todo lo commiteado desde la del 16/11): el revisor de condiciones ya no se traba con una decisión que DeepSeek rechaza siempre (la anota "no se sabe" y corta por hoy), anota lo gastado en rondas que terminan en error (antes no contaba para su tope), juzga el precio hasta la decisión SIGUIENTE y no hasta la resolución de mañana, y solo compara con el piso un saldo en dólares. El piso de US$ 5 vive ahora en `config/infra.yaml > deepseek.piso_saldo_usd`, compartido con el chat de la maqueta. `foto_datos.py` escapa `<` (un `</script>` en lo que leyó la cartera 1 cortaba el bloque de datos) y cuenta los tests en vez de tenerlos fijos. El collector carga el catálogo adentro del `try`. Coherencia: "Movió sin que se cumpliera" ya no mezcla los "no se sabe". `multidict` 6.9.1 y `urllib3` 2.8.0 por pip-audit. **Deployada el 12/12/2026 a las 21:43 UTC** (16:43 NY, dentro de la ventana 16:00-17:30 con autorización explícita del autor, después de comprobar en `llm_decisiones` que las 5 decisiones del día estaban terminadas y `ok`). En el VPS se instalaron solo `multidict` y `urllib3` (ruff, mypy y pytest-cov no van en producción). Verificado: las 6 carteras se reconstruyeron desde sus 444 órdenes (las mismas que antes del deploy), capitales iguales al centavo salvo el movimiento de precios, sin decisión extra, healthcheck 9/9; el código del trader (`core`, `consigna`, `cerebro`, `ciclo`, `portfolio`, `vigia`) quedó idéntico byte a byte: en `src/` solo cambió `collector/main.py`. El cron de las 23:10 UTC corre desde esa noche con el revisor nuevo.

**Reinicio del 10/12/2026 (06:27 UTC)**: no fue un deploy. `unattended-upgrades` instaló `libc6` y `needrestart` reinició `alpha-bot`; se cerró en orden y las carteras se reconstruyeron desde las órdenes. Revisado el 12/12 y **no se cambió nada de Ubuntu**: el timer corre a las 06:00 UTC + hasta 60 min (01:00-02:00 NY; en el historial, siempre entre 06 y 08 UTC), lejos de las 16:30 NY; aunque cayera después de las 16:30, el loop decide al arrancar porque `toca_decidir` sale de la base, no de la memoria; `Automatic-Reboot` está apagado (el droplet nunca se reinicia solo).

**Tres hallazgos del deploy (02/11)**: (1) la caja del carry (3012) estaba **vacía desde el 07/08**: sus consultas apuntaban a `carry_snapshots` (0 filas) y no a `carry_snapshots_54d`. Arreglado. (2) Al VPS le faltaba el archivo de la migración `a6b7c8d9e0f1`, aunque la base la tenía aplicada, y `alembic upgrade` fallaba: **el deploy no subía `migrations/`**. Se sincronizó a mano; **desde el 16/11 `scripts/deploy_vps.ps1` sube `migrations/versions/` y corre `alembic upgrade head` antes del restart**. (3) PowerShell le pegaba un BOM a la clave al mandarla por ssh; el script ahora la filtra.

**Revisión del 02/11 (skill 0001: code review + seguridad + simplificación + dependencias)**: 10 hallazgos arreglados antes de que arranque el experimento. Los que cambian cómo corre: (1) **la primera decisión también espera a las 16:30 de NY** (antes arrancaba al instante: ETFs vistos con la sesión abierta y una falsa alarma de SLO-1 al día siguiente); (2) **las predicciones de ETFs de fin de semana y feriados no se guardan** (repetían la del último día hábil y se contaban hasta tres veces en el criterio principal); (3) los avisos (sin clave, sin saldo, tope) **no gastan los 3 intentos del día**; (4) una decisión válida que llega en la ronda que cruza el tope de $0,25 ya no se tira. El pre-registro se corrigió en esos dos puntos (todavía sin firmar). Dependencias con CVE subidas: aiohttp 3.14.5, cryptography 50.0.2 (salto de versión mayor; la usa solo ccxt), certifi 2026.10.23. **Deployado y verificado en el VPS el mismo 02/11** (dependencias instaladas allá también, healthcheck 9/9, 0 errores).

### Estados anteriores (HISTÓRICO, no se reescriben)

**>>> 🔵 HISTÓRICO 02/11/2026 — TREND FOLLOWING ARCHIVADO (corrió del 07/08 al 02/11, 87 días). <<<**
Terminó en **$991,43 (−0,86%)**, peor caída 14,4%, 41 órdenes, $1,52 de comisiones. **Comprar y esperar 50/50 hizo +18,3% en el mismo período.** Una sola señal en todo el período (se encendió el 21/08 y siguió encendida durante la caída de octubre): no se puede concluir nada del rendimiento. Tablas `trend_*_87d` (VPS y local), tablero `localhost:3013`. Para reactivarlo: `trend.enabled: true` y `llm_trader.enabled: false`. **Costos corregidos el 02/11/2026**: su paper cobraba 0,07% por orden (el fee de futuros) aunque opera spot; ahora cobra 0,12% (0,10% de spot + 0,02% de deslizamiento), y lo ata un test. El backtest del patio también se había hecho con 0,07%: con el costo real el replay da **0,7 puntos menos por año** (32,7% contra 33,3%). Las decisiones no cambian.

Lo que sigue es el estado del trend al 09/09/2026, como registro:
`src/trend_main.py` vía `trend.enabled: true`. **BTC y ETH sobre su media de 200 días → comprado; abajo → efectivo; exposición escalada a un objetivo de volatilidad del 30%. Mercado SPOT, sin apalancamiento (no existe la liquidación).** Arrancó el 07/08 con $1000 y la señal en CERO.

**Al 09/09 (33 días): la señal se encendió el 21/08 y el bot COMPRÓ.** Equity **$1.066,60 (+6,66%)**, MaxDD 2,05% desde el pico, 75,8% invertido ($808) / 24,2% en efectivo, **14 órdenes**, $0,88 de fees totales. Verificado con `tools.ops.status` corrido en el VPS, no de memoria. El vol targeting viene recortando la exposición (87% → 85% → 77% → 76%) porque la volatilidad medida subió a ~40% contra el objetivo de 30% — funcionando como debe.

**Comprar y esperar le sigue sacando ventaja**, y **es exactamente lo prometido, no una falla**: los 14 días iniciales en efectivo fueron 14 días de mercado subiendo sin él. Gana menos en los años buenos, pierde mucho menos en los malos, y el malo todavía no llegó.

**Plomería 33 días: impecable.** Snapshots sin huecos, decide todos los días, datos frescos. **El 09/09 el droplet se reinició** (por el reset de contraseña de root para agregar el swap) **y el bot volvió a levantar solo**: primera prueba real de que sobrevive un reboot del VPS. **Un solo cambio de señal en todo el período: no se puede concluir NADA sobre el rendimiento.**

**De dónde salió**: `patio_de_recreo/` (84 corridas de 9 mecánicas con cheque en blanco del autor). Único sobreviviente. **15-25% anual esperable** (al 07/08: backtest 31%, walk-forward honesto 9,7%, mediana de la familia 27,4%; los tres se mueven con los datos, ver la nota de patio_de_recreo/HALLAZGO.md, y los tres se calcularon con el fee de futuros: con el de spot, ~0,7 puntos menos), MaxDD -25.4%, 6/6 años sin pérdida seria, P(perder la mitad)=0%. **Escala hasta $10M** (conserva 88% del CAGR) — lo único probado que no muere con capital. No gana más que comprar y esperar (39.6%): pierde muchísimo menos (-25% vs -76%). En 2022 hizo -3.9% contra -65.2% del hold; en 2026 +0.0% contra -37.7%.

**PARIDAD VERIFICADA** (la pieza que faltó con el carry): `tools/analysis/trend_replay.py` corre el core REAL día por día sobre 6 años y compara contra el backtest → **2409/2409 señales idénticas en BTC y ETH, 0 días de diferencia** (re-verificado el 02/11/2026 con la DB local hasta el 04/10; eran 2351 el 07/08 y 2378 el 02/09 — el total crece con los datos, el 100% no). La paridad se mide con el costo del backtest, para comparar decisiones y no tarifas; lo que rinde con el costo real se imprime aparte. Los parámetros viven en `src/trend/core.py`, NO en un YAML, justamente para que nadie los cambie sin re-correr el replay. **Si tocás un parámetro, re-corré el replay o el bot deja de ser la estrategia validada.**

**>>> 🔵 SE BUSCÓ FUERA DE CRIPTO Y NO HAY NADA MEJOR (07-09/09/2026) — `afuera/` <<<**
El autor dio cheque en blanco para explorar sin límites. **~1.700 corridas**, 9 universos (clases de activo, sectores, países, bonos, materias primas, monedas), ~15 mecánicas, hasta 27,7 años de datos de Yahoo Finance, más **cinco investigaciones en paralelo** por familias que el proyecto nunca había tocado.

**Resultado: 4 muertos, 1 vivo.** El expediente completo en `afuera/REGISTRO.md` (pre-registro firmado), `afuera/EXPLORACION_LIBRE.md` (las 1.600 corridas) y `afuera/CIERRE_AGENTES.md` (los cinco frentes).

- **Volatilidad (VRP)**: la anomalía EXISTE (+3,67 puntos sobre 33 años, estable fuera de muestra) — primera del proyecto que se confirma empíricamente — y **muere igual**: a igual riesgo da 7,66% contra 10,00% de la vara. No es una ineficiencia, es un precio justo.
- **Acciones individuales** (56 años, Dow): la ventaja era **sesgo de supervivencia** (+4,19 pp anuales por tener solo las que no quebraron).
- **Pares / arbitraje estadístico**: Sharpe por década 1,54 → 1,32 → 0,75 → −0,04 → −0,23. Se extinguió en 45 años.
- **Macro / curva de tasas**: p-valor 0,002 y **daba igual** — toda la ventaja venía de que el efectivo rendía 6-9%; con tasas en cero la señal destruye valor.
- **VIVO — cripto + tradicional**: 60/40 pasivo en una cuenta + **el bot que ya corre** en la otra, 70/30, rebalanceo trimestral. Sharpe **1,42** contra 0,82 y 1,24 de las partes por separado, porque la correlación entre cajas es **0,075**. A igual riesgo 16,3% vs 8,9%, ganando **6 de 6 cortes**. Sobrevive el escenario en que BTC no rinda nunca más (+1,87 pp con BTC a −10%/año) porque el trend se sale y el capital vuelve al 60/40.

**Tres advertencias que NO hay que perder**: (1) la correlación se está muriendo — BTC vs S&P pasó de 0,02 (2014-17) a **0,48** hoy, y todo depende de eso; (2) BTC **no es refugio**: en el peor 5% de días del S&P cae más que el S&P; (3) son 11,9 años y tres ventanas independientes.

**Es un candidato, no un hallazgo**: le falta el pre-registro firmado que mató a todo lo demás. Pero no requiere escribir código — es una decisión de asignación de capital sobre dos cosas que ya existen. Con $10.000 son +$740/año contra $72 de VPS: la primera vez en el proyecto que la cuenta cierra.

**Antes de proponer explorar algo nuevo, leer `afuera/CIERRE_AGENTES.md`.** Momentum multi-activo, reversión, long-short, VIX, factores, pares y regímenes macro YA se probaron, con veredicto y con datos.

**Cuándo NO funciona**: en mercados laterales largos da CERO (2026: +0.0%). Es un paracaídas con motorcito, no una máquina de plata. 43% del tiempo en efectivo sin rendir. Un día de demora en ejecutar se come un cuarto del resultado. **2 meses de paper NO validan la estrategia** (51% de las ventanas de 60 días no tiene ni un cambio de señal): validan la plomería, y el panel de Grafana lo dice explícitamente separando criterios "PLOMERIA" de "ESTADISTICO (no evaluable aún)".

**Infra**: tablero en `localhost:3010` — abrirlo con `scripts/ver_tablero.bat` (doble clic: levanta túnel + Grafana + navegador, idempotente). El 3010 es siempre la estrategia que corre; cajas archivadas: 3013 trend (desde 02/11/2026), 3012 carry, 3011 futuros. DBs local y VPS reseteadas el 07/08 con backup previo (`backups/backup_{local,vps}_pre_trend_*`); el carry quedó archivado en `carry_positions_54d`/`carry_snapshots_54d`; datos de mercado intactos. Whitelist del collector reducida a BTC+ETH y pandas sacado del bot vivo (RSS 397→364 MB) para mitigar los OOM kills. **Swap del VPS: HECHO el 09/09/2026** — 2 GB activos y persistentes (verificado por SSH). Ojo para el futuro: la consola web normal de DigitalOcean no sirve (usa SSH, y el password login está deshabilitado); hay que usar **Recovery Console**, que es VNC al hipervisor.

---

**>>> 🔴 HISTÓRICO 06/08/2026 — 54 DÍAS DE CARRY EN PAPER: RESULTADO ~$0, Y EL EXPERIMENTO MIDIÓ OTRA COSA. <<<**
El carry corrió del 13/06 al 06/08 sin intervención (54 días, sin gaps). Resultado: funding cobrado +$3.83, costos de entrada+salida -$3.80 → **neto +$0.03** (APY bruto 2.6% sobre capital, ~0% neto). La delta-neutralidad SÍ se confirmó en vivo: **maxDD 0.20%** mientras BTC hacía 63.5k → 57.7k → 67.2k → 64.4k. Pero la causa del rendimiento pobre no es el mercado: **`src/carry_main.py:64` usa `pair_registry.whitelist()` = 8 pares** (heredados de la estrategia de funding muerta) **cuando el EXP-03 se validó con `approved()` = 36 pares**. Simulación con exposición real (funding a media exposición, costos completos): 36 pares → mediana **7.95%** (2026: +7.95%); 8 pares → mediana **4.92%** (2026: **-1.15%**). El 2.6% observado encaja con la fila de 8. **El carry no está muerto: está sin medir.** Cuarta aparición del patrón "la herramienta asume ≠ el bot hace". Sobre escalar capital: **no cambia el porcentaje** (todos los costos son proporcionales; el único fijo es el VPS ~$72/año) — converge a ~8%, el mismo rango que un earn de USDT sin infra ni riesgo de ejecución. Detalle completo en ROADMAP ("🔴 VEREDICTO DEL CARRY"), `.tex` (`sec:carry-veredicto-54d`) y addendum en `reports/experimentos/03_carry_delta_neutral.md`. **Dos defectos operativos abiertos**: (1) `CarryPortfolio.init()` (`src/carry/portfolio.py:36`) reconstruye el cash sin el costo de entrada de la posición abierta y `equity()` suma funding ya contado en cash → el equity mostrado (+$3.86) se despegó del real (+$0.03); arreglar antes de cualquier medición nueva. (2) **30 kills del proceso en 54 días**, varios OOM killer (VPS 861/961 MB, sin swap).

**>>> ESTADO ANTERIOR (13/06/2026) — EL VPS CORRE EL CARRY DELTA-NEUTRAL EN PAPER ($1000). La tesis predictiva de funding murió (ver abajo); el carry (EXP-03) se implementó como módulo operable y desde el 13/06 corre en el VPS para ver cómo rinde en vivo 1-2 meses (server pago). <<<**
El bot del VPS ya NO corre la estrategia de funding: corre **`src/carry_main`** (vía el selector en `src/main.py` que dispara con `carry.enabled: true` en user.yaml — el systemd no se pudo cambiar, sudo de $VPS_USER restringido). Estado al arranque: posición BTC abierta día 0 ($500/pata long spot + short perp, base spot-perp -0.05%), $1000 inicial, esperando cobrar funding cada 8h. Ambas DBs (local y VPS) reseteadas el 13/06 con backup previo (backups/backup_{local,vps}_pre_carry_*); datos de mercado (funding_rates/candles/OI) intactos. El carry es módulo autocontenido `src/carry/` (core puro + live + portfolio + loop), tablas propias `carry_positions`/`carry_snapshots`, 17 tests (suite 199). El bot de funding (`src/loops/`, `src/main.run_bot`) NO se borró — queda como referencia, inactivo.

**Cómo está montado el carry** (para futuras sesiones): `src/carry/core.py` (decide entrar/rotar/salir por funding 30d settled, histéresis de costo de rotación 0.38%), `live.py` (CarryExecutor 2 patas, paper con precios reales spot+perp, live con apertura atómica), `portfolio.py`, `loop.py` (cobra settlements nuevos + decide cada 30min). Entry point `src/carry_main.py`. Config: `carry.enabled` en user.yaml, `fees.spot_taker_pct` en infra.yaml. Para volver al bot de funding: `carry.enabled: false` + restaurar `max_open_positions`.

**Por qué se llegó acá (tesis predictiva MUERTA con método):** la serie de experimentos del 11-12/06 (`reports/experimentos/`) mató la tesis tres veces con criterios pre-registrados — percentil global (campaña), percentil por par (EXP-01, salto de zona) y funding+OI (EXP-02, la señal se evaporó 92% en 2024-26: 600→50 trades; la ineficiencia fue arbitrada). La serie `Alternativas/` mató otras tres mecánicas (arb entre exchanges, basis, cascadas). **El único sobreviviente es el carry delta-neutral (EXP-03): APY real ~8-11%, 0% prob. de año negativo, maxDD -1.46%, aguanta costos x3.** Tesis final en el .tex (`sec:tesis-final`). La config P12 de abajo quedó como referencia histórica de lo que el bot operaba en paper.

Config (`config/sweep_best.yaml`): `long_only: true | percentile_long: 12 | lookback_readings: 4 (32h) | take_profit_pct: 10 | stop_loss_pct: 1.5 | max_hold_hours: 48 | min_hold_hours: 8`. Sizing `max_position_pct: 0.30 | max_open_positions: 3` (user.yaml) = 90% exposición máx, 10% reserva.

**Cambio de sizing del 08/06/2026**: pasó de 2 slots × 30% (60% exposición, del 04/06) a **3 slots × 30%** (90% exposición). Motivo: con 2 slots y cap 30% el bot dejaba 40% del capital permanentemente ocioso. El Monte Carlo modo bloque (ver abajo) mostró que 3×30% es el punto dulce: ret mediana +7.95% vs +5.26% de 2 slots, a cambio de DD peor 13.9% vs 11.3% (sigue lejos del circuit breaker en 18%). Se descartó 33% (DD peor 15.2%, muy cerca del CB) y 50%×2 (peor en todo). Al aplicarlo se cerraron las 3 posiciones abiertas (TRX/AAVE/ETH, neto +$6.97) y se reinició el bot.

**Monte Carlo reescrito el 08/06/2026 (modo bloque)**: `tools/analysis/monte_carlo.py` tenía un defecto serio — sampleaba trades sueltos y NO modelaba concurrencia de posiciones ni clustering de SL, así que subestimaba el drawdown por partida doble. El número viejo decía "DD peor 7.89%"; el modo bloque nuevo (samplea ventanas temporales contiguas + aplica el sizing real con cap y slots) dice **DD peor 13.9-15.2%** para la config real. Ahora tiene `--mode block` (default) y `--mode trade` (viejo, cota optimista). Las 4 funciones puras viejas se conservan (15 tests siguen pasando). **Lección: el stress test viejo mentía sobre el riesgo del bot real.** Pendiente Fase B: auditar si otros tests tienen desajustes test-vs-realidad parecidos.

**🔴 CAMPAÑA DE RE-DERIVACIÓN 10-11/06/2026 — RESULTADO: LA ESTRATEGIA NO TIENE EDGE OPERABLE. LEER ANTES QUE NADA.**
Tras la auditoría (abajo), el autor ordenó corregir TODAS las fuentes de verdad y re-derivar parámetros desde cero: universo por mérito (19→36 pares, sale ENJ), funding settled oficial completo (96.910 valores insertados + 1.134 corregidos), velas completas, y sweep direccional estricto (long_only / short_only / both × 3 períodos × 8.768 configs, sin look-ahead, SL honesto). **Resultado: la config que opera el bot (P12 long-only) da PF 0.85/0.91/0.85 (agregado/2020-22/2023-26) — PIERDE; win rate real ~18-20% (el SL siempre-activo corta lo que el simulador viejo dejaba "aguantar"); ningún candidato de ninguna dirección supera PF 1.3 con estabilidad temporal** (mejor LONG 1.02-1.19; mejor SHORT 1.18-1.21 con zona óptima que salta P95→P80 entre períodos). El PF≈1.75 de referencia era artefacto de los 3 bugs. **NO se efectivizó ninguna config, NO se tocó la whitelist, NO se reconstruyó el VPS** — efectivizar el "menos malo" sería overfit a ruido. El bot sigue en paper con P12 (inofensivo, mantiene el pipeline de datos vivo) hasta la decisión estratégica del autor. Expediente completo: `reports/sweep_summary.md` (entrada 10-11/06), opciones estratégicas en ROADMAP. El `.tex` tiene el caso de estudio (`sec:caso-auditoria-campania`).

**⚠️ Auditoría integral del 10/06/2026 — leer ROADMAP "Hecho 10/06/2026" antes de citar números de referencia.** Se auditó TODO el proyecto (docs + 98 .py + verificación empírica contra DB local, VPS vía túnel y API oficial de Binance). 15 fixes commiteados, suite 163→165. Tres hallazgos GRAVES, todos con el patrón "la herramienta asume ≠ el bot hace": (1) el backtest tenía el **SL desactivado durante el min_hold** (el `continue` estaba antes del chequeo de SL; el bot vivo ejecuta SL siempre) → **el PF≈1.75 de P12 y todo número de referencia es cota optimista hasta re-correr el sweep**; (2) el collector vivo guardaba **predicciones** de funding (premiumIndex, congeladas ~8h antes del settlement) en vez de tasas liquidadas — verificado: ningún valor coincidía con el oficial; LOCAL ya reparado (1.031 valores corregidos), **VPS pendiente de deploy + reparación (decisión del autor, cambia el experimento en curso)**; (3) el Monte Carlo modo bloque incluía SHORTs fantasma (no pasaba `long_only`) → la tabla que decidió el sizing 3×30% se calculó con pool contaminado, re-correr. También arreglados: crash de loop salía con exit 0 (systemd no reiniciaba), resumen diario descontaba fees DOS veces (pnl_usd ya es neto), refresh de whitelist del collector era un no-op, pandas se cargaba igual en el VPS vía ml/scorer, y 8 más (detalle en ROADMAP). Pendiente de decisión: unificar los criterios de go-live (hay TRES versiones contradictorias: CLAUDE.md, .tex y report.py).

**Por qué se cambió de P15/P75 a P12 long-only** (ver "Caso de Estudio: Migración a long-only P12" más abajo):
1. El split temporal del 04/06 mostró que el lado SHORT no tiene edge estable (se fugaba al borde del grid, óptimo distinto en cada período). Sacarlo subió el PF de ~1.33 a ~1.75 y bajó el drawdown a la mitad.
2. Entre P10/P12/P15 long-only se eligió P12 por **estabilidad**: su PF SUBE en el período reciente (1.61 agregado → 1.75 en 2023-2026) y tiene el PF_std más bajo (0.93). Se eligió por PF_std + comportamiento en cambio de régimen, NO por el delta de PF (que cae dentro del ruido).
3. lb4 (32h) y TP10 ganaron en el sweep — dimensiones nuevas que nunca se habían barrido.

Es **hipótesis a validar en paper forward**, no verdad sellada. El experimento previo (P15/P75, solo 9 días, 23 trades — muestra no relevante) está archivado en DB LOCAL como `*_9d`.

**Cambios de código del 04/06**: signal_loop filtra señales SHORT si `long_only`; compute_stake ahora aplica el cap `max_position_pct` (antes lo ignoraba y deployaba ~100% del equity, más agresivo que los Monte Carlo). `tests/` reorganizado en `health/` y `stress/`. Grid del sweep editable en `config/sweep_grid.yaml`. 160 tests OK.

---

**Fresh start 15/04/2026**: toda la DB fue borrada (trades, funding, candles, signals, signal_rankings, benchmarks, portfolio_snapshots, sweep_results). El bot arrancó de cero con $1000 de balance inicial y la primera configuración del sweep (P15/P97).

**Segundo reset 28/05/2026**: tras 42 días con la config P15/P97, el experimento terminó en PF=0.864, 107 trades (105 cerrados + 2 abiertos), equity $935.88, drawdown 14.58%, **0 SHORTs en todo el período** (P_short=97 era tan extremo que no hubo señales SHORT). Detectado además que el sweep que justificó P15/P97 tenía look-ahead bias en los percentiles globales (sección "Caso de Estudio: El sweep tenía look-ahead bias" — corregido el 27-28/05/2026 con un sweep estricto walk-forward que dio óptimo nuevo P15/P75 PF=1.48).

Decisión: archivar el experimento P15/P97 en la DB LOCAL como tablas `*_42d` (espejo exacto del VPS al momento del shutdown) y resetear el VPS para arrancar con P15/P75. Ver "Caso de Estudio: Reset del experimento y arranque P15/P75" más abajo y `ROADMAP.md` sección "Hecho 28/05/2026".

**Estado al 29/05/2026 (~02:30 UTC)** — segundo reset (rápido) tras auditoría matemática:
- Bot operando en VPS con **P15/P75 SL 1.5 TP 8 Hold 8-24h** (config del sweep estricto) **+ los fixes matemáticos del 29/05**.
- Día 1 verdadero (las 14h del primer arranque P15/P75 del 28/05 12:17 se descartaron porque la lógica matemática estaba con bugs).
- Balance inicial $1000. 0 posiciones abiertas al momento del restart 02:26 UTC.
- Sensores A/B/C activos. La primera signal cycle generó 4 señales LONG, todas mostrando `strength_pct` (nuevo campo).
- Los criterios para pasar a live (30+ trades, PF > 1.3, edge > 0.5%, MaxDD < 18%) **se cuentan desde acá**, no acumulando con los 107 del experimento viejo ni con las 14h del primer arranque P15/P75.

**Fixes matemáticos aplicados el 28-29/05/2026** (ver "Caso de Estudio: Auditoría matemática del 28/05/2026" más abajo):
- Taker fee corregido 0.04% → 0.05% (real de Binance Futures USDT-M VIP 0).
- Sharpe ratio reescrito correctamente (returns diarios anualizados con sqrt(252)).
- Strength normalizada (`strength_pct` en escala 0..1) para que LONG y SHORT compitan en la misma vara.
- Sweep ahora muestra 3 rankings paralelos (score, PF_mean, consistency) en lugar de solo el score.
- `rolling_cumulative` loggea warning si hay gaps temporales mayores a 25h en la ventana.
- Benchmarks devuelven error explícito en lugar de fallback silencioso.
- Bug `pf=0` cuando `gross_loss=0` corregido (ahora cap en 10).

**Pendiente**: re-correr sweep estricto con fees corregidos. El PF=1.48 actual está calculado con fees 25% menores a los reales — el número honesto va a bajar un poco. Ver ROADMAP.md.

**Histórico al 16/05/2026** (experimento P15/P97 ya archivado en `*_42d`): 81 trades cerrados, equity ~$1007, drawdown 8% desde peak $1095. Win rate 39.5%, PF 1.02. Dos pares freezeados activos: CRV (desde 13/05) y AAVE (desde 16/05) por racha macro (PPI +6% el 13/05 disparó risk-off general).

---

## Pendiente cercano (hacer en próximas sesiones)

- ✅ **Token del bot de Telegram rotado el 24/12/2026.** El anterior quedó revocado y Telegram lo
  rechaza con 401.

### 🟢 ESTADO ACTUAL (02/11/2026): el VPS corre el TRADER DEEPSEEK (EXP-04) en paper — ARRANCÓ el 02/11 a las 23:15 ART

Cuatro carteras de papel de $1.000 (DeepSeek con internet, DeepSeek solo con precio, comprar y
esperar, al azar) sobre BTC, ETH, SPY, QQQ, GLD, TLT y USO. Pre-registro:
`reports/experimentos/04_trader_deepseek.md`. El trend quedó archivado (`trend_*_87d`, tablero 3013).
La clave se cargó el 02/11 (saldo 10 USD) y las cuatro decidieron juntas a las 21:15 de NY; el
primer día costó $0,026 entre las dos carteras de DeepSeek.

**Pendiente, en orden:**
1. **Firmar el pre-registro** (el autor), cuanto antes: todavía no hay ninguna predicción resuelta,
   así que la firma sigue valiendo como "antes de ver resultados".
2. **A las 2 semanas (16/11/2026)**: revisar la plomería del pre-registro (decide todos los días,
   menos de 1 fallida cada 10) y comparar el gasto estimado contra el saldo real de DeepSeek
   (`tools.ops.deepseek`). Si difieren más de 30%, corregir los precios de `infra.yaml`.
3. **A los 180 días (01/05/2027)**: evaluar con los criterios del pre-registro, sin renegociarlos.
3b. **Cartera 5 (EXP-05, con cortos)**: arrancó el 11/11/2026 (su primera decisión, 16:30 NY). A
   las 2 semanas (25/11), mirar que decida todos los días y que, cuando corta, el capital se mueva
   en contra si el activo sube. **Veredicto: 10/05/2027**, con los criterios de
   `reports/experimentos/05_cartera_con_cortos.md` (5 contra 1 en el mismo período + aciertos de
   sus cortos). Pendiente del autor: **firmar ese pre-registro**.
3c. **Cartera 6 (EXP-06, apalancada hasta 3x)**: se sumó el 16/11/2026; arranca en su primera
   vuelta de las 16:30 NY. A las 2 semanas, mirar que decida todos los días, que `llm_intereses`
   sume una fila por hora, y que el vigía loguee cada hora (`Vigía:` en el journal) con el peor
   margen. **Veredicto: 180 días después de su primera decisión**, con los criterios de
   `reports/experimentos/06_cartera_apalancada.md` (6 contra 5 + aciertos los días con más de
   1,5x). Pendiente del autor: **firmar ese pre-registro**.
3d. **Pestaña Coherencia (21/11/2026)**: ¿DeepSeek es tímido o atrevido con sus números, y hace
   lo que escribe en sus "cambiaría si"? La segunda la contesta `tools/ops/revisar_condiciones.py`
   (cron diario 23:10 UTC en el VPS, tabla `llm_condiciones`, tope US$ 1/mes propio y piso de saldo
   US$ 5). Leerla cuando la 1 tenga 30 casos de cada lado y ~100 condiciones cumplidas. Con eso y
   más de un régimen de mercado visto, decidir si vale la pena una **cartera 7** (la 1 + su propio
   historial de aciertos), con pre-registro propio. Los siete lineamientos que salieron de esto
   (The Devil's Plan T3E4) están en la guía, `sec:trader-deepseek-lineamientos`.
4. *(Hecho el 02/11: cargar la clave. Ver "Hecho".)*
5. *(Hecho el 16/11: el deploy sube `migrations/versions/` y corre `alembic upgrade head` antes
   del restart. Ver "Hecho".)*

(El ítem 6, el costo del trend, se hizo el mismo 02/11: ver "Hecho".)

### 🔵 EXPLORACIÓN FUERA DE CRIPTO — CERRADA 09/09/2026, con un candidato vivo

**~1.700 corridas**, 9 universos, ~15 mecánicas, hasta 27,7 años de datos, más cinco
investigaciones en paralelo. Expediente en `afuera/` (pre-registro firmado, las 1.600
corridas, y el cierre de los cinco frentes). **4 muertos, 1 vivo.**

**El vivo**: 60/40 pasivo en una cuenta + el bot que ya corre en la otra, 70/30, rebalanceo
trimestral. Sharpe **1,42** contra 0,82 y 1,24 de las partes por separado (correlación entre
cajas: 0,075). A igual riesgo 16,3% vs 8,9%, ganando 6 de 6 cortes. Con $10.000 son
+$740/año contra $72 de VPS — la primera vez que la cuenta cierra.

- **Lo que falta para que sea un hallazgo y no un candidato**: el pre-registro firmado
  ANTES de atacarlo, que es lo que mató a todo lo demás. No requiere escribir código: el
  bot ya es la caja B y el 60/40 se compra en dos clicks.
- **Lo que hay que vigilar si algún día se implementa**: la correlación se está muriendo
  (BTC vs S&P pasó de 0,02 en 2014-17 a **0,48** hoy). Todo el resultado depende de eso.
- **Antes de proponer explorar otra mecánica**: leer `afuera/CIERRE_AGENTES.md`. Momentum
  multi-activo, reversión, long-short, VIX, factores, pares y regímenes macro ya se
  probaron, con veredicto y con datos.

### 🟡 LO QUE QUEDÓ DEL AFILADO DE INGENIERÍA (09/09/2026)

Se hicieron los 8 items. Los dos que faltaban —tests E2E y observabilidad
estructural— se cerraron el mismo día en seis fases (ver "HECHO 09/09/2026 — E2E y
observabilidad" más abajo). **Cobertura 42% -> 48%**, suite 323 -> 365.

**Deployado el 10/09/2026 y verificado contra el VPS**: migración `a6b7c8d9e0f1`
aplicada (es head allá), `slo_samples` recibiendo las cuatro métricas, healthcheck con las
alertas nuevas, cron en pie, **9/9 OK**. Los SLO-3 y SLO-4 arrancaron en "sin datos, skip"
por diseño: piden 3 muestras de memoria (~3h) y 20 llamadas a Binance (~10h) antes de
opinar.

**El deploy dejó dos hallazgos**, los dos en el script que se estrenaba (`24846a2`):

1. **El paso 5 del deploy nunca podía pasar.** El chequeo que verifica que el código subido
   importe —*antes* del restart, el único momento en que volver atrás sale gratis— llevaba
   un `print("...")` dentro de un `-c` entre comillas simples. PowerShell traduce `\"` a `"`,
   esas comillas cierran el string en el shell remoto y Python recibe un literal sin cerrar.
   **El modo de falla era el peor**: abortaba los deploys *sanos*, así que el aprendizaje
   natural habría sido dejar de usar el script. Un guardia que le pega a todo el mundo
   termina despedido, y ahí perdés el guardia.
2. **El script no subía `tools/ops/`**, que corre por cron en el VPS. Había que acordarse a
   mano. Ahora va junto con el código.

### ✅ HECHO 09/09/2026 — E2E contra Postgres real y observabilidad estructural

Los dos pendientes de ingeniería, cerrados en seis fases con un commit cada una.

**Fase 1 — Diagnóstico** (`13ab32e`). La cobertura se priorizó por *cuánto duele si se
rompe*, no por el porcentaje: cubrir las estrategias archivadas subiría el número sin
proteger nada. Docker no estaba disponible, así que la base efímera se levanta contra el
PostgreSQL local en vez de un contenedor.

**Fase 2 — Infraestructura** (`ffe8ada`). `tests/e2e/conftest.py` crea una base efímera de
verdad, le corre las migraciones y la destruye. Tiene un candado que se niega a tocar
cualquier base cuyo nombre no termine en `_e2e_efimera`, y a la base real del proyecto
aunque el nombre coincidiera. **El primer test encontró un bug de producción**: `alembic
upgrade head` fallaba desde cero porque `strength_pct` la creaba el `schema.sql` y la
migración `d3e4f5a6b7c8` la volvía a crear. El proyecto no se podía reconstruir desde
cero y nadie lo sabía, porque el setup histórico usó `alembic stamp`.

**Fase 3 — Los E2E** (`03d88c1`). 16 tests contra base real: que el collector escriba en
cada tabla que dice alimentar (el collector zombie), que la decisión del trend se
persista, que el candado de frescura frene al bot con velas viejas, y que la contabilidad
se reconstruya después de un reinicio — el test que el carry nunca tuvo, y que le habría
mostrado el equity despegado del real. Hay uno que sabotea la config sacándole la clave
`data` y exige que el arranque **falle ruidosamente**: sin él, los otros no probarían nada.
Cobertura 42% -> 48%; `trend/live.py` 21% -> 66%.

**Fase 4 — SLOs** (`030dd11`). `docs/slos.md` con cuatro objetivos, cada uno con el
incidente que lo justifica. Medir el estado real dejó un hallazgo: el umbral de frescura de
`candles` estaba en 2h y el peor gap real medido era de **1,93h** — a cuatro minutos de la
primera falsa alarma.

**Fase 5 — Instrumentar** (`2de56c1`). Tabla `slo_samples` + `src/utils/metricas.py`.
**Postgres y no Prometheus**, decidido por costo de mantenimiento: el bot genera ~30
muestras diarias y Prometheus es otro contenedor que puede caerse en un VPS de 961 MB. La
regla del módulo es *medir nunca puede romper lo medido*: todo va envuelto en `try/except`
que traga y loguea en DEBUG, el único lugar del proyecto donde eso es correcto.

**Fase 6 — Alertas y cierre** (esta). Los SLO-3 y SLO-4 alertan por Telegram desde el
healthcheck que ya corría por cron, con el cooldown de 12h que ya existía. Cada umbral pide
además una **ventana** y un **mínimo de muestras**, porque el modo de falla que importa no
es no alertar: es alertar de más y entrenar al operador a ignorar el aviso. El SLO-1 bajó
de 36h a **26h** (el peor intervalo real sobre 47 decisiones fue 24h 16s; 36h dejaban
perder un día entero, y un día de demora se come un cuarto del resultado anual). Dos
paneles nuevos en el tablero del trend.

**Lo que NO cubren**: que la estrategia sirva (eso necesita ~4,7 años), que los datos sean
correctos y no solo frescos, y los errores lógicos. Un bot que decide todos los días con
datos frescos y sin caerse pasa los cuatro SLOs aunque alguien le haya cambiado la media
móvil de 200 a 20 días. Contra eso está `trend_replay.py`, no el tablero.

### ✅ HECHO 10/09/2026 — Resiliencia y reproducibilidad

Seis fases, un commit cada una. El objetivo no era agregar features sino **aprender
cómo falla el sistema**, y el método fue el mismo en todas: medir antes de afirmar.

**Fase 1 — Inventario** (`reports/plan_resiliencia_20260910.md`). Cinco puntos donde
el camino que mueve plata puede quedar inconsistente, cada uno **ejecutado** y no
leído. Dos salieron distintos de lo que sugería el código.

**Fase 2 — Reproducibilidad** (6 E2E). De una base vacía hasta que el bot decide, con
la contabilidad cerrando. Más idempotencia y `head → baseline → head`. Mi primer test
estaba mal: exigía que el baseline bajara, y su `NotImplementedError` es deliberado.
Quedó un test que **protege** esa decisión.

**Fase 3 — Matar el proceso** (7 E2E). Arreglado F1-C: `peak_equity` salía de un
acumulador que se perdía si el snapshot no llegaba a escribirse. Medido: pico real
$2.799, el bot recordaba $2.000, y con BTC a 40.000 el drawdown real era 35,7% contra
10,1% reportado — el criterio "caída máxima < 35%" **no se disparaba**.

**Fase 4 — Cuando el mundo falla** (12 tests). Arreglado F1-E, el grave: faltaba el
precio de un símbolo y el bot **emitía las órdenes al revés**. Ahora emite cero.
Arreglado F1-D. F1-A quedó **detectado, no resuelto**: el exchange es un sistema
externo y no hay forma de atar la orden y el `INSERT`.

**Fase 5 — `kill -9` en producción.** Recuperación **30,3 segundos**, contabilidad
intacta campo por campo. Apareció F5-A: cada reinicio dispara una decisión extra.

**Fase 6 — Limpieza.** Ruff en **cero**, mypy limpio en los **62 archivos** (no solo
en el bot vivo). Cobertura global 48% → **49%**, producción 56% → **58%**. Los
arreglos deployados y verificados en el VPS.

**Lo que quedó abierto, y por qué:**

| Qué | Por qué no se arregló |
|---|---|
| F1-A: orden ejecutada sin registrar | Estructural. Solo se puede detectar, y ya se detecta al arrancar |
| F5-A: decisión extra por reinicio | Arreglarlo cambia *cuándo* opera el bot. 6 de 35 días, 5 sin órdenes. Para cuando entre dinero real |
| F1-C: ventana ciega de 1 hora | Si el pico ocurre entre dos snapshots no quedó en ningún lado. Se acotó, no se eliminó |

**El script de deploy falló tres veces en dos días**, cada una por una razón distinta
(comillas que no sobreviven tres capas, `tools/ops` que no se subía, y un glob que se
rompe de dos formas opuestas según la consola). Las tres están arregladas y
documentadas en el propio script. Ninguna se habría encontrado sin usarlo de verdad.

### 🟢 Actualizaciones del sistema operativo en el VPS

- **Estado**: pendiente, no urgente. 66 paquetes, 1 de seguridad estándar (visto el 09/09).
- **Actualizado el 12/12/2026**: las de **seguridad** ya se instalan solas (`unattended-upgrades`,
  solo orígenes `-security`, 06:00-07:00 UTC, sin reinicio automático) y `needrestart` reinicia
  los servicios afectados (así se reinició el bot el 10/12). No se cambió la configuración.
- **No se hicieron el 09/09 a propósito**: son cambios no planificados sobre un sistema que
  anda bien, pueden tardar y pedir reboot.
- **Cómo**: `sudo apt update && sudo apt upgrade` desde la consola de root (ver
  `sec:swap-vps` en el `.tex` para cómo entrar: **Recovery Console**, no la Droplet Console).
  El bot sobrevive reinicios — verificado el 09/09.



### ✅ HECHO 09/09/2026 — Afilado de ingeniería (5 de 6 items)

Tras una evaluación honesta del proyecto (68/100: método de investigación 85, ingeniería 50),
se aplicaron los cinco items que no requerían acceso root:

1. **CI local**: hook de pre-commit versionado en `scripts/hooks/` que corre los tests antes de
   cada commit. Se activa con `scripts/instalar_hooks.bat`. El linter avisa pero no bloquea.
2. **Test de paridad genérico**: `tests/test_simlab_paridad.py` + **Mandamiento 13** en
   ARCHITECTURE.md. Es la lección de los seis bugs convertida en regla, no en gesto.
3. **Motor único**: `tools/analysis/simlab.py` reemplaza 4 copias (~740 líneas duplicadas).
   `patio_de_recreo/lab.py` queda INTACTO a propósito: es la referencia congelada que validó el
   trend, y el test verifica que el canónico no se le despegue.
4. **ruff + mypy** configurados en `pyproject.toml`. 129 → 8 errores de ruff. Los 5 `zip()` sin
   `strict=` se resolvieron uno por uno (la respuesta correcta es distinta en cada caso).
5. **Tests de los módulos críticos sin cobertura**: `exit_loop` (11), `shutdown` (6),
   `liquidity` (7).

**Suite 254 → 323 tests** (el 290 fue un total intermedio del mismo día; después se sumaron los sensores, el resumen diario y el ML deshabilitado). El bot del VPS no se tocó.

**Lo único que queda del afilado es el swap** (item 6), que necesita root — ver abajo.



### 🟢 ESTADO ACTUAL (07/08/2026): el VPS corre TREND FOLLOWING en paper

- **Qué corre**: `src/trend_main.py` (vía `trend.enabled: true` en user.yaml). BTC y ETH sobre su
  media de 200 días → comprado; abajo → efectivo; exposición escalada a un objetivo de volatilidad
  del 30%. **Mercado SPOT, sin apalancamiento: no existe la liquidación.** $1000 de capital.
- **De dónde salió**: exploración libre en `patio_de_recreo/` (84 corridas, 9 mecánicas). Único
  sobreviviente. Números: 15-25% anual esperable (al 07/08: backtest 31%, walk-forward 9,7%), MaxDD -25.4%,
  6 de 6 años sin pérdida seria, 0% de probabilidad de perder la mitad. **Escala hasta $10M** (88%
  del CAGR) — lo único probado que no muere con capital.
- **Paridad verificada**: `tools/analysis/trend_replay.py` corre el core REAL día por día sobre 6
  años. **2351/2351 señales idénticas al backtest en ambos activos** (07/08; el total crece con los datos). Es la pieza que faltó con el
  carry. Si alguien toca un parámetro, hay que re-correrlo o el bot deja de ser lo validado.
- **Estado al arrancar**: BTC y ETH bajo su MA200 → señal en CERO, el bot en efectivo.
- **Estado al 02/09/2026 (26 días)**: la señal se encendió el **21/08** y el bot compró. Equity
  **$1041,59 (+4,2%)**, MaxDD 5,0%, 85% invertido, 11 órdenes, $0,81 de fees. Comprar y esperar hizo
  +21,2% en el mismo período: **el bot va 5x abajo, y es lo esperable** (los primeros 14 días estuvo
  en efectivo mientras el mercado subía). Desde que entró va parejo (+4,16% vs +3,64%). Plomería
  impecable: 645 snapshots sin huecos, 0 muertes del proceso. Un solo cambio de señal → cero
  conclusiones posibles sobre el rendimiento.
- **Tablero**: `localhost:3010` (lo abre `scripts\ver_tablero.bat` de una).

**Lo que estos 2 meses SÍ y NO validan** (dicho antes de empezar, para no repetir el error del carry):
- SÍ: la plomería — que el bot decida todos los días, ejecute y no se caiga. Son las filas
  "PLOMERIA" del panel de criterios.
- NO: la estrategia. El 51% de las ventanas de 60 días no tiene ni un cambio de señal, y hay 29%
  de probabilidad de terminar negativo por azar del período. Las filas "ESTADISTICO" del panel
  dicen "NO EVALUABLE AUN" a propósito.

**Avisos que vas a recibir por Telegram**: arranque del bot, cada compra/venta, alertas del
healthcheck (si deja de decidir o los datos se atrasan) y un **latido semanal los domingos 12:00
UTC** (`tools/ops/resumen_semanal.py`, en el cron del VPS). El latido existe porque con la senal
apagada el silencio es ambiguo: si el domingo NO llega el mensaje, algo se rompio aunque no se
sepa que. Es un dead man switch.

**Pendientes del trend**:
1. **Vigilar** (lo hace el tiempo). Revisar el panel cada tanto; el criterio de plomería es lo único
   accionable en este plazo.
2. **Swap en el VPS** — ver abajo, es lo único que requiere al autor.
3. Si algún día se va a real: API keys **spot** en .env + `paper_trading.enabled: false`. El código
   live ya está.

### ✅ SWAP EN EL VPS — HECHO el 09/09/2026

- **Estado**: HECHO. 2 GB de swap activos y persistentes.
- **Verificado** (por SSH, no reportado): `Swap: 2047 MB total, 0 usado` |
  `/swapfile file 2G 0B prio -2` | `swappiness = 10` | bot `active`.
- **Cómo se hizo**: la consola web normal de DigitalOcean NO sirve para esto —
  se conecta por SSH y el droplet tiene el login por contraseña deshabilitado
  (correcto, viene de la auditoría del 29/05), así que falla con "All configured
  authentication methods failed" tengas o no contraseña. **Hay que usar
  "Recovery Console"**, que es VNC al hipervisor y no pasa por sshd. Antes hay
  que resetear la contraseña de root desde Access → Reset Root Password.
- **El swap está en `/etc/fstab`**, así que sobrevive reinicios. El
  `vm.swappiness=10` se fijó en vivo y en `/etc/sysctl.conf`.
- **Efecto colateral útil**: el reset de contraseña reinicia el droplet, y el bot
  volvió a levantar solo. Primera prueba real de que sobrevive un reboot del VPS.
- El script de referencia quedó en `scripts/agregar_swap_vps.sh`.

### 🔴 ESTADO ESTRATÉGICO (actualizado 12/06/2026): tesis predictiva MUERTA con método; único vivo = carry delta-neutral

- **Qué pasó** (expediente completo en `reports/experimentos/`): las opciones 1 y 2 de la decisión del 11/06 SE EJECUTARON con criterios de muerte pre-registrados. Resultado: percentil por par (EXP-01) MUERTO por salto de zona entre períodos; funding+OI (EXP-02) MUERTO — el filtro de OI sí enriquecía la señal (PF 1.7-1.9 en screening, mejora +0.2/+0.4 sobre base) pero la señal se evaporó 92% en 2024-26 (600→50 trades: la ineficiencia fue arbitrada por jugadores más rápidos). **Carry delta-neutral (EXP-03) PASA con stress tests**: APY real ~8-11%, 0% prob. de año negativo (bootstrap 5.000 años), maxDD histórico -1.46%, aguanta costos x3, bull y bear.
- **La cuenta que mata lo predictivo**: el proyecto necesita ~60 trades/mes con edge 0.5% para +5-8%/mes; lo mejor del período reciente deja 1.7 trades/mes ≈ +0.3%/mes. Sin frecuencia no hay negocio.
- **Estado del VPS**: bot en modo recolector (`max_open_positions: 0`), código nuevo deployado el 11/06, funding del VPS reparado y verificado contra el oficial (healthcheck 6/6 con candado nuevo). No opera — no hay nada validado operable con la infra actual.
- **Serie `Alternativas/` cerrada el 12/06**: las 3 mecánicas nuevas (arb de funding entre exchanges, basis trade, cascadas de liquidación) murieron contra sus criterios pre-registrados. Sobrevive solo el carry. Tesis final del proyecto escrita en el .tex (`sec:tesis-final`).
- **DECISIÓN TOMADA (13/06): se implementó y desplegó el carry en paper.** El autor pidió, teniendo 1-2 meses de server pagos, dejar el carry corriendo en vivo (paper) para ver cómo rinde. Hecho: módulo `src/carry/` operable, ambas DBs reseteadas (backup previo), VPS corriendo `carry_main` con $1000, posición BTC abierta día 0 el 13/06. Ver "Hecho 13/06/2026".
- **Pendiente del carry**:
  1. ~~Vigilar el paper 1-2 meses~~ **HECHO — 54 días corridos (13/06 → 06/08). Ver "🔴 Veredicto del carry" abajo: el experimento midió una versión mutilada (universo de 8 pares en vez de 36).**
  2. ~~Healthcheck del carry~~ HECHO (13/06): `check_carry_collecting_funding` en healthcheck.py.
  3. ~~Panel de Grafana~~ HECHO (13/06): dashboard "Carry Delta-Neutral" en grafana/carry, instancia en 3010.
  4. **Para ir a LIVE real (DESCARTADO para este proyecto** — el autor decidió no poner plata real, esto es solo aprovechar el server pago). Si algún día se reactiva: API keys spot+futuros en .env + validar apertura atómica con montos chicos. El código live ya está, detrás de `paper_trading.enabled`.
  5. Cron del healthcheck en el VPS: sigue apuntando al bot; ya cubre el carry porque corre con `carry.enabled`. Sin acción.

### 🔴 VEREDICTO DEL CARRY tras 54 días de paper (06/08/2026): el experimento midió otra cosa

- **Estado**: pendiente de decisión del autor
- **Prioridad**: alta (define si el proyecto sigue o se archiva)
- **Propuesto el**: 06/08/2026

**Resultado crudo** (13/06 → 06/08, $1000, BTC, 163 settlements, 0 rotaciones, sin intervención):
funding cobrado +$3.83, costo entrada -$1.90, costo salida -$1.90 → **neto +$0.03**. APY bruto
2.6% sobre capital, ~0% neto. **MaxDD 0.20%** mientras BTC hacía 63.5k → 57.7k → 67.2k → 64.4k
(la delta-neutralidad SÍ se confirmó en vivo; el rendimiento no).

**Causa raíz (lo importante)**: `src/carry_main.py:64` usa `pair_registry.whitelist()` = **8 pares**
heredados de la estrategia de funding muerta. El EXP-03 se validó con `approved()` = **36 pares**.
Simulación cruzando universo × exposición real (funding a media exposición, costos completos):

| Universo | prototipo x1.0 | **real x0.5** | 2024 | 2025 | 2026 | peor año |
|---|---|---|---|---|---|---|
| 36 aprobados | 16.54% | **7.95%** | 10.92% | 7.07% | 7.95% | +1.65% |
| 8 whitelist | 10.49% | **4.92%** | 6.13% | 2.66% | -1.15% | -1.15% |

Es la **cuarta aparición** del patrón "la herramienta asume ≠ el bot hace" (SL del backtest,
funding predicho del collector, SHORTs fantasma del MC). Acá disfrazado de configuración:
nadie escribió un bug, el módulo nuevo tomó la lista que estaba a mano.

**Sobre escalar capital**: no cambia el porcentaje. Todos los costos son proporcionales al
notional; el único costo fijo es el VPS (~$72/año). El carry converge a ~8% y se planta — el
mismo rango que un earn de USDT sin infra ni riesgo de ejecución. No es negocio de escala retail.

**Acciones si se decide cerrar la pregunta bien** (en este orden):
1. Cambiar `carry_main.py:64` a `pair_registry.approved()`.
2. Backfillear los 36 pares en el VPS (hoy recolecta 8; por eso tampoco se puede reconstruir a
   posteriori qué habría rendido en estos 54 días). Ver también el pendiente #4 de la auditoría
   del 10/06, que pide lo mismo por otro motivo.
3. **Verificar que los 36 tengan mercado SPOT líquido en Binance** — NUNCA se chequeó y el carry
   compra spot de verdad. Si varios no lo tienen, el universo efectivo es < 36 y la tabla es optimista.
4. Otros ~2 meses de paper → número honesto.

**Defectos operativos detectados** (no cambian el veredicto, sí valen para cualquier bot futuro):
- `CarryPortfolio.init()` (`src/carry/portfolio.py:36`) reconstruye el cash sin el costo de entrada
  de la posición abierta (vive solo en memoria vía `apply_open`), y `equity()` suma funding que ya
  está en cash. Con 30 reinicios, el equity mostrado (+$3.86) se despegó del real (+$0.03).
  **Arreglar antes de cualquier medición nueva** — si no, el próximo experimento también miente.
- **30 kills del proceso en 54 días**, varios confirmados OOM killer (VPS 861/961 MB, sin swap).
  El bot se recupera solo y no perdió settlements, pero es goteo silencioso. Opciones: agregar swap,
  upgrade a droplet 2GB (~$6/mes más), o achicar el footprint.

Documentado en: `.tex` (`sec:carry-veredicto-54d`), `reports/experimentos/03_carry_delta_neutral.md`
(addendum 06/08), CLAUDE.md.

### Acciones derivadas de la auditoría integral del 10/06/2026 (parcialmente superadas por la campaña)

- **Estado**: pendiente — los fixes de código ya están commiteados en LOCAL (ver "Hecho 10/06/2026"), pero quedan 4 decisiones/acciones operativas:
- **Prioridad**: ALTA (1 y 2), media (3 y 4)

1. **Deploy del fix del collector al VPS + reparación de funding_rates del VPS**. El collector vivo guardaba la PREDICCIÓN del funding (premiumIndex) en vez de la tasa liquidada — verificado contra la API oficial: ningún valor coincidía. El fix está en `src/collector/funding.py` y el script de reparación en `migrations/data/2026_06_10_repair_funding_predicted_rows.py` (ya aplicado en LOCAL: 1.031 updates + 370 inserts). Para el VPS: `scp` de `src/`, correr el script (con `--dry-run` primero), `systemctl restart alpha-bot`. **OJO: cambia las señales del experimento en curso** — decisión del autor si conviene aprovechar para resetear o seguir.
2. **Re-correr el sweep estricto + Monte Carlo con los fixes**. El backtest tenía el SL desactivado durante el min_hold (el bot vivo lo ejecuta siempre) y el Monte Carlo incluía SHORTs fantasma — TODOS los números de referencia (PF≈1.75 de P12, DD 13.9% del modo bloque, tabla de sizing 3×30%) son cota optimista. Hasta re-correr, tratarlos como techo, no como referencia.
3. **Unificar los criterios de go-live**: hoy hay TRES versiones distintas — CLAUDE.md (30 trades, DD<18%), el .tex (150 trades, DD<12%, validar ambos lados — esto último quedó obsoleto con long-only), y `tools/analysis/report.py` (30 trades, DD<15%, edge $1). Decidir UNA y propagarla.
4. **Backfill de pares approved no-whitelist**: el collector (y el `--backfill`) solo recolecta la whitelist (8), así que 11 de los 19 pares `approved` están congelados en ~abril en la DB local. Los próximos sweeps van a comparar pares con ventanas de datos distintas. Antes del próximo sweep: backfillear los 19 (`tools/ops/backfill_extended.py` o extender el backfill a `approved`).

### Endurecimientos de seguridad opcionales (29/05/2026)

- **Estado**: ⏸ evaluadas y descartadas por ahora (el autor: "con lo que hiciste alcanza")
- **Prioridad**: baja (defensa en profundidad, no tapan agujero crítico)
- **Cuándo retomarlas**: si el autor decide endurecer más, o antes de pasar a live

Requieren acceso sudo en el VPS (vía consola web de DigitalOcean o agregando clave SSH a root), porque ahora `$VPS_USER` solo puede correr comandos del bot.

1. **Instalar fail2ban**: bloquea IPs después de N intentos fallidos de SSH. Hoy no aporta seguridad real (SSH solo por clave) pero baja ruido en logs y previene un DoS por agotamiento de conexiones. Comando: `sudo apt install fail2ban && sudo systemctl enable --now fail2ban`.
2. **Cambiar puerto SSH a uno alto** (ej. 2222 o random). Reduce 95% el ruido de fuerza bruta. Editar `Port 2222` en `/etc/ssh/sshd_config`, abrir el puerto en UFW (`sudo ufw allow 2222/tcp`), `sudo systemctl reload ssh`, y **antes de cerrar la sesión actual probar con `ssh -p 2222 $VPS` en otra terminal** para no quedar afuera.
3. **Actualizar ccxt** (4.5.47 → última estable). Toca el código que interactúa con el exchange, por eso lo dejé pendiente: requiere correr la suite completa (e2e incluidos) y hacer un ciclo de paper trading observado para asegurar que el comportamiento no cambió.
4. **Ejecutar `pip-audit` periódicamente**: `.venv/Scripts/pip.exe install pip-audit && pip-audit`. Detecta CVEs publicados en las dependencias instaladas. Idealmente cada vez que se corra el discovery trimestral.
5. **Acceso administrativo al VPS**: si en algún momento se necesita instalar paquetes o modificar configuración del sistema, hay dos caminos:
   - Consola web de DigitalOcean (requiere setear password de root en el panel de DO).
   - Agregar clave SSH a `/root/.ssh/authorized_keys` (más cómodo, requiere acceso por consola web una vez para el setup inicial).

### Re-correr sweep estricto con fees corregidos — OPCIONAL, ya no bloqueante

- **Estado**: ⏸ superado en la práctica. El split temporal + sweep long-only del 04/06/2026 ya re-corrió el sweep estricto con los fixes de fees y dio el óptimo nuevo (P12 long-only). Ver "Hecho 04/06/2026 — Migración a P12 long-only". Las dos entradas viejas que pedían "correr el sweep estricto con fees corregidos" (propuestas 27/05 y 28/05) se movieron a Hecho.
- **Prioridad**: baja
- **Cuándo**: solo si en una re-validación trimestral futura querés volver a barrer el grid completo desde cero.
- **Por qué ya no urge**: el bot vivo opera P12 long-only (sweep del 04/06 con fees corregidos). El número de referencia ya es honesto. No hay un sweep pendiente que cambie la decisión operativa actual.

---

## Pendiente antes de pasar a live (Fase 3)

> Estas tareas tienen sentido cuando el bot va a manejar dinero real. Hacerlas ahora con paper trading es invertir en infra que se va a desactualizar antes de usarse.

### Fase 3.1 — Métricas estructurales con Prometheus (o equivalente simple)

- **Estado**: ✅ HECHA el 09/09/2026 — **se eligió la opción simple**, como recomendaba esta
  misma entrada. Tabla `slo_samples` en Postgres (migración `a6b7c8d9e0f1`) +
  `src/utils/metricas.py`. Cero tecnología nueva: Grafana ya estaba conectado. La
  justificación completa está en el docstring de la migración, y se resume en que este bot
  genera ~30 muestras diarias — Prometheus resolvería un problema de escala que no existe,
  a cambio de un proceso más que puede caerse en un VPS de 961 MB.
- **Estado anterior**: pendiente
- **Prioridad**: alta (cuando estés a punto de pasar a live)
- **Cuándo**: cuando los criterios de live estén cerca de cumplirse
- **Propuesto el**: 27/05/2026
- **Por qué**: hoy no hay forma de ver "¿cuántos signal_cycles en la última hora tuvieron errores?" o "¿cuál es el p99 de duración del exit_cycle?". Para operar con dinero real, esas preguntas tienen que ser instantáneas, no requerir grep de logs.
- **Cómo (dos opciones a discutir cuando llegue el momento)**:
  - **Opción simple**: tabla `bot_metrics` en Postgres + `bot.record_metric("signal_cycle_duration_ms", value, labels={"component":"signal"})`. Grafana ya está conectado, lo grafica gratis. Cero tecnología nueva.
  - **Opción estándar**: Prometheus en Docker, librería `prometheus_client` en Python, scrape cada 15s. Alertmanager para alertas estructuradas. Más potente pero más infra que mantener.
- **Recomendación**: opción simple primero. Saltar a Prometheus solo si la opción simple se queda corta.

### Fase 3.2 — SLOs explícitos

- **Estado**: ✅ HECHA el 09/09/2026 — `docs/slos.md` con cuatro SLOs, cada uno con el
  incidente que lo justifica, más las alertas en `tools/ops/healthcheck.py` y dos paneles en
  el tablero del trend. **Los SLOs candidatos de abajo NO son los que quedaron**: hablaban
  de funding rates, open_interest y exit_loop, que son de la estrategia de funding (muerta).
  Los que quedaron miden la estrategia que corre hoy. Se dejan como registro de que la idea
  es del 27/05 y la ejecución fue otra.
- **Estado anterior**: pendiente
- **Prioridad**: alta (pre-live)
- **Cuándo**: cuando exista la infra del 3.1
- **Propuesto el**: 27/05/2026
- **Por qué**: hoy "salud del bot" es subjetivo ("parece estar bien"). Para live hay que cuantificar: "el collector debe insertar funding_rates con <10 min de retraso 99% del tiempo". Eso permite alertas precisas.
- **Cómo**: archivo `docs/slos.md` con objetivos numéricos. Queries en Grafana/Prometheus que midan cumplimiento. Alertas cuando se viola.
- **SLOs candidatos** (a refinar cuando se haga):
  - Collector inserta funding rates dentro de los 10min del cierre esperado (00:00/08:00/16:00 UTC), 99% del tiempo.
  - Collector inserta open_interest cada 5min ± 2min, 99% del tiempo.
  - Exit_loop ejecuta SL dentro de los 2 min de que se cruza el precio, 99.9% del tiempo.
  - Healthcheck pasa (5/5 OK) 99% del tiempo.

### Fase 3.3 — Post-mortems formales

- **Estado**: ✅ **HECHA el 11/09/2026**. `docs/postmortems/` con seis archivos: la
  plantilla (ocho campos, cada uno justificado), cuatro expedientes que cubren once
  incidentes, y `SINTESIS.md`, que es el entregable real.

  **Lo que salió de leerlos juntos**, y no se veía en ninguno por separado:
  **cero de once incidentes los encontró un test.** Los tests previenen regresiones
  —verificado: cada arreglo tiene el suyo— pero no descubren este tipo de error,
  porque un test verifica que el código haga lo que el autor esperaba, y en los
  once lo que el autor esperaba *era* el error.

  Apareció además una categoría que no estaba en el plan: **tres casos de
  prevención mal calibrada** (la regla de los "5-10 minutos" que no alcanzaba, el
  umbral de velas a 4 minutos de la falsa alarma, el paso 5 del deploy que fallaba
  sobre los deploys sanos). Peor que no tener prevención: da la tranquilidad de
  estar cubierto sin estarlo.

  **Y se verificaron las cinco acciones preventivas prometidas en mayo**: cuatro
  cumplidas, una a medias (el invariante del orden de tasks quedó en `CLAUDE.md` y
  no en el código, que es donde lo vería quien refactorice).
- **Estado anterior**: pendiente
- **Prioridad**: media (pre-live)
- **Cuándo**: antes de live; después es proceso continuo
- **Propuesto el**: 27/05/2026
- **Por qué**: hoy los incidentes (ARIA, collector zombie, etc.) están en CLAUDE.md como "casos de estudio" mezclados con narrativa. Para live conviene formato fijo: qué pasó, cuándo, cómo se detectó, impacto, fix, prevención.
- **Cómo**: carpeta `docs/postmortems/` con plantilla y archivo por incidente. Migrar los casos viejos (ARIA, sweep contaminado, collector zombie) a este formato. Revisión trimestral: releer todos y chequear que las acciones preventivas se implementaron.
- **Plantilla esperada**: título, fecha, severidad, detectado por, qué pasó (timeline), impacto, fix, lecciones, acciones preventivas con responsable y fecha.

### Fase 3.4 — Logs centralizados con Loki (opcional)

- **Estado**: pendiente
- **Prioridad**: baja
- **Cuándo**: solo si Fase 2 (logs estructurados) se queda corta
- **Por qué**: Loki permite query rápido sobre logs históricos sin abrir SSH al VPS y hacer grep. Pero hoy con un solo nodo y poco volumen, `grep` alcanza. Loki tiene sentido cuando hay múltiples servicios o cuando vos no querés tocar el VPS cada vez que querés debug.

---

## Largo plazo (cuando crezca el bot, no antes)

### Tests E2E completos con DB de test

- **Estado**: ✅ HECHA el 09/09/2026. No se usó `testcontainers` ni `pytest-postgresql`:
  Docker no estaba disponible, así que la base efímera se crea contra el PostgreSQL local
  con un candado de nombre (`*_e2e_efimera`) que impide tocar la base real. Corren con
  `pytest -m e2e` y están excluidos del hook para que siga en ~4 segundos.
- **Estado anterior**: idea
- **Prioridad**: media
- **Propuesto el**: 27/05/2026
- **Por qué**: en Fase 1 hice tests "tipo E2E" que mockean todo, pero no testean contra una DB real. Tests más confiables requieren fixture de DB efímera (`testcontainers` o `pytest-postgresql`).
- **Cuándo**: cuando agregar funcionalidad nueva sea frecuente y los bugs de integración se vuelvan caros.

### Documentar invariantes implícitos del código

- **Estado**: idea
- **Prioridad**: baja
- **Propuesto el**: 27/05/2026
- **Por qué**: el bug del collector zombie sobrevivió 42 días porque dependía de un invariante implícito ("`_funding_loop` debe ser la primera task en la lista"). Si alguien refactoriza y cambia el orden, rompe todo sin saber. Necesita comentario explícito o assert.
- **Cómo**: agregar comentarios "INVARIANTE:" en lugares clave del código. Donde haya assumpsiones no obvias, ponerlas en código (`assert`) cuando sea barato.

---

## Hecho (referencia histórica)

### 12/12/2026 — Deploy de la revisión 0001 y revisión del reinicio automático

Deployada con `scripts/deploy_vps.ps1` a las 21:43 UTC, dentro de la ventana de 16:00-17:30 NY
con autorización explícita del autor y con las 5 decisiones del día ya terminadas. Detalle y
verificación en Estado. Ubuntu: revisado (timer, `needrestart`, `Automatic-Reboot`, recuperación
del loop) y sin cambios, porque no hay riesgo de perder una decisión.

### 19/11/2026 — Se sacó el WebSocket de liquidaciones del collector

La tabla `liquidations` no recibía nada desde el 15/04/2026 (99.774 filas, última el 15/04 18:17
UTC, el día del collector zombie), aunque el journal decía "Liquidation WebSocket connected" en
cada arranque. Se encontró al sacar la foto de la maqueta. Se decidió **sacar el loop y no
arreglarlo**: ninguna estrategia que corrió desde abril la usa, el tablero que la mostraba está
archivado, y la idea que la necesitaba (cascadas de liquidación, `Alternativas/04`) ya está muerta
y se probó con velas, porque Binance no da el histórico de liquidaciones. Mantenerla era una
conexión abierta todo el día en un VPS con poca memoria, y arreglarla obligaba a sumarla al
healthcheck para vigilar algo que nadie lee. **No se investigó por qué dejó de guardar.**

Qué cambió: el collector tiene 4 loops (se borró `src/collector/liquidations.py` y salió
`websockets` de `requirements.txt`; no lo usaba nada más, el vigía va por aiohttp). **La tabla y
sus filas quedan** como registro, igual que `src/signals/liquidations.py` (el detector, apagado).
Si algún día se vuelve a las cascadas, el listener está en el historial de git (commit anterior
a este) y hay que sumarlo al healthcheck desde el primer día. No toca nada del trader DeepSeek.


**19/11/2026 — La maqueta (diorama del Escritorio) puesta al día.** Estaba en la foto del 05/11
con cuatro carteras. Ahora: seis carteras (carpas reacomodadas en 2×3 entre el portón de Wall
Street y el río; seis estandartes en el cuartel y en el panel), los cortos (soldado de espaldas
con estandarte negro), lo prestado de la 6 (capa dorada; hasta 60 soldados), el vigía arriba de
la torre de la esquina de Wall Street con alarma de liquidación, dos historias nuevas ("Vender en
corto", "La apalancada y su vigía"), la vara de "decir siempre lo mismo" en "Se corrige el
examen", los veredictos de la 5 y la 6, el deploy con migraciones, el selector de día con
flechas (17 días) y textos que decían "cuatro carteras". Foto de datos nueva con
`tools/reino/foto_datos.py` (nuevo, con `tests/health/test_reino_foto.py`). Verificado con Chrome
headless: las 12 historias paso por paso, claro y oscuro, y ancho de celular.

**19/11/2026 — Guía `.tex` leída entera y puesta al día.** Pedido del autor. Además de marcar
como históricas las secciones de funding que hablaban en presente, se corrigieron cosas que
estaban mal hoy: (1) `python -m src.main --dry-check` se presentaba como "ver señales sin operar"
y hoy arranca el trader DeepSeek (gastaría la cuenta del experimento); (2) la base local se
describía como "espejo del VPS que se sincroniza solo en el 5433" — el 5433 es la base del VPS
por el túnel y la local no se actualiza sola; (3) la tabla de componentes tenía los puertos
cruzados; (4) Docker figuraba como que arranca solo; (5) el reset de base usaba `sql/schema.sql`
(hoy se arma con `alembic upgrade head`); (6) rutas de tests viejas, `run_sweep.py`, "P12 es el
óptimo actual"; (7) la memoria del 18/11 contaba 360 → 258 MB sin decir que son picos de arranque
(verificado con `slo_samples`: el RSS baja solo en ~20 h). Se sumaron: Parte II apuntando a
`docs/LEVANTAR_TODO.md` y `levantar_todo.bat`, la sección del chat de la maqueta
(`sec:maqueta-chat`), el pendiente del token de Telegram en el historial (antes solo estaba
acá), tablas `llm_*`, ciclos del trader, vigía y glosario. No se compiló.

**18-19/11/2026 — Tablero: colores de las carteras y la pestaña ¿Acierta?** (1) La 6 no tenía
color fijo y Grafana le daba el violeta de la 1 en "Capital de cada cartera"; ahora es amarilla.
"6 contra 5" y "Cuántas veces su capital tiene expuesto" (copiados de otros) les daban color a
carteras que no muestran; limpiados. Test nuevo `test_cada_cartera_tiene_su_color_en_todos_los_graficos`
(color fijo por cartera en cada gráfico de líneas, el mismo en todos, sin repetir; falla contra el
tablero viejo). Título "(5 carteras)" → "(6 carteras)" (también en los README y en el `.tex`).
(2) ¿Acierta? rehecha: tabla nueva arriba (`panel-58`, una fila por cartera con aciertos,
**"Diciendo siempre lo mismo"**, aciertos cuando dijo baja / sube, Brier), y "Por activo" y
"Calibración" pivotadas (carteras en columnas, orden 1-2-5-6, nombres cortos). La vara usa
hindsight y NO es parte del pre-registro: es para leer. Al 18/11 decir siempre "baja" acertaba
61-74%; solo la 1 la superaba (67% vs 61%). Consultas probadas contra la base del VPS; capturas en
claro y oscuro. **Pendiente vencido**: la revisión de plomería + gasto de las dos semanas
(16/11) del EXP-04 todavía no se hizo.

**14/11/2026 — "5 contra 1" no se podía leer desde el 11/11.** El gráfico está en %, y al
crearlo se le copió del gráfico de capital la línea fija de los $1.000: eje hasta 1200% y las dos
carteras planas abajo. Ahora la referencia es 0% ("Punto de partida"). Los datos nunca estuvieron
mal, solo la escala. Lo encontró la verificación con capturas de las pestañas, no un test; el test
que impide que vuelva está en `test_tablero_llm_estructura.py` (falla contra la versión vieja).

**14/11/2026 — El tablero del 3010 pasó a pestañas.** Pedido del autor: navegarlo como el menú
de una página. Ocho pestañas (Resumen, 1 · Internet, 2 · Solo precio, 5 · Cortos, 3 y 4 ·
Controles, ¿Acierta?, Movimientos, Salud), cada una con su dirección (`?dtab=salud`). Usa el
formato nuevo de Grafana (v2beta1): la conversión la hizo el propio Grafana 12.4.2 en una caja
descartable, y se compararon los 38 paneles uno por uno contra el original (mismas 39
consultas). Verificado con Chrome headless haciendo clic en cada pestaña, en 1280, 1366, 1600 y
1920 de ancho, primero en la caja de prueba y después en el 3010 real. Encontrado al verificar:
la barra no entraba en 1280 (nombres acortados), la presentación se cortaba (más alta), "Órdenes"
daba `dtab=rdenes` (Grafana se come las tildes), Grafana no relee el archivo solo (hay que
reiniciar la caja) y un error de log de Grafana con todo tablero v2 (inofensivo, documentado).
La caja `grafana-llm` quedó con la versión fija (12.4.2): las archivadas siguen en `latest` y en
el formato clásico. Test nuevo `tests/health/test_tablero_llm_estructura.py` (cada panel en
exactamente una pestaña; probado rompiendo el tablero de cuatro maneras). Manual en
`grafana/llm/README.md`.

**16/11/2026 — Cartera 6: la 5 con apalancamiento hasta 3x (EXP-06).** Pedido del autor: ver
cómo se comporta DeepSeek con apalancamiento, con un vigía segundo a segundo que no gaste la API
de DeepSeek. Pesos de -3 a 3, suma en valor absoluto ≤ 3, **8% anual** sobre lo expuesto por
encima del capital (tabla `llm_intereses`, migración `c8d9e0f1a2b3`, cobrado hora por hora y
antes de cada orden) y **liquidación si el capital cae debajo del 25% de lo expuesto** (con 3x,
un 11% en contra). El vigía (`src/llm_trader/vigia.py`) escucha el WebSocket de Binance (un precio
por segundo) y pide los cinco ETFs a Yahoo en un solo pedido cada minuto con la bolsa abierta;
calcula el margen en memoria y solo toca la base si liquida. El loop de 15 minutos repite el
chequeo como red de seguridad. Se sumó **sin tocar EXP-04 ni EXP-05**: huellas de la 1, la 2 y la
5 en `tests/test_llm_apalancado.py`. Tablero: pestaña "6 · Apalancada" y cinco consultas que
habrían mostrado a la 6 con el nombre de la 5 (el mismo `ELSE` del 11/11). De paso, cerrado el
pendiente del deploy: `scripts/deploy_vps.ps1` sube `migrations/versions/` y corre `alembic
upgrade head` antes del restart. Simplificaciones anotadas en el pre-registro (3x en ETFs pide
portfolio margin, una sola cuenta, sin multa de liquidación, se liquida todo).

**11/11/2026 — Cartera 5: DeepSeek con internet y permiso para vender en corto (EXP-05).** Pedido
del autor: que la IA también pueda ganar cuando cree que algo baja. Es la 1 con pesos de -1 a 1
y la suma en valor absoluto ≤ 100% (sin apalancamiento). Se sumó **sin tocar EXP-04**: lo que
reciben la 1 y la 2 quedó idéntico, y `tests/test_llm_cortos.py` lo ata con una huella. Arranca
sola, cuenta sus propios días y no se fotografía antes de decidir. El test e2e nuevo encontró que
el número de día salía del timestamp y no del día de la decisión (daba "Día -7"); arreglado antes
de subir. El tablero etiquetaba como "4 · Al azar" a cualquier cartera nueva (un `ELSE` en cinco
consultas): arreglado, con sección propia para la 5 y un test e2e que corre todas las consultas
del tablero. Deployado y verificado en el VPS el mismo día (healthcheck 9/9, cinco carteras
cargadas, ninguna foto de la 5 antes de su primera decisión). Simplificación anotada: no se cobra
el costo de mantener un corto (préstamo del ETF, funding del perpetuo).

**05/11/2026 — Manual para levantar todo sin ayuda.** `docs/LEVANTAR_TODO.md`, con cada comando
probado, y `scripts\levantar_todo.bat` / `estado_todo.bat`. Arreglados de paso: el túnel que nunca
arrancaba solo, `ver_tablero` que anunciaba "lista" sin comprobarlo, y Docker, que ahora se abre
solo. `tests/health/test_manual_levantar.py` impide que el manual quede viejo.

**05/11/2026 — Pre-registro de EXP-04 firmado.** El autor aceptó el resultado, sea cual sea. La
firma es posterior al arranque (28 predicciones resueltas, 14 de la cartera 1); los criterios son
los commiteados antes de la primera decisión.

**05/11/2026 — Chat de la maqueta (`tools/reino/`).** Preguntas sobre el proyecto contestadas por
DeepSeek, con animación en la maqueta 3D. Servidor local que guarda la clave, corpus limpio de
secretos, guion en vocabulario cerrado, tope mensual y piso de saldo para proteger a EXP-04. Ver
CLAUDE.md, "El chat de la maqueta". Pendiente, si hace falta: que lea la base en vivo y una
sección en la guía `.tex`.

### 02/11/2026 — Arrancó el experimento, y la documentación quedó al día

- **Clave cargada y experimento en marcha**: la línea `DEEPSEEK_API_KEY=` quedó lista en el `.env`
  de la PC, el autor la completó, y `scripts/cargar_clave_deepseek.bat` la copió al VPS (DeepSeek la
  aceptó; saldo 10 USD). Las cuatro carteras decidieron juntas a las 21:15 de NY. La 1 (internet)
  quedó 53% invertida tras 7 búsquedas; la 2, 84%. Costo del día: $0,026.
- **Documentación**: la guía `.tex` tenía dos meses de atraso (última revisión 11/09). Se leyó
  entera y se actualizó: sección nueva del trader DeepSeek, el trend pasado a archivado con cómo
  terminó y la corrección de la comisión, y correcciones de lo que había quedado viejo (qué corre
  hoy, la contraseña de Grafana que decía `admin`, las cajas por estrategia, el healthcheck 9/9,
  el umbral de velas de 3h, el servicio `grafana-llm`, credenciales, seguridad del 02/11, el matiz
  de los post-mortems). Validada sin compilar (entornos, llaves, refs, caracteres). También se
  pusieron al día los tres README, `De_Claude_Para_Claude.md`, `docs/slos.md` (SLO-1 por cartera
  de DeepSeek, SLO-2 y SLO-4 con el trader) y los índices de `tests/`, que no tenían los archivos
  del trader.
- **El sitio `web/`** también: la era V se cierra con el final del trend y la comisión
  equivocada, y hay una era VI para el trader DeepSeek (32 capítulos, encadenados). Los conteos
  de los títulos ahora salen de los datos: el de las dobles entradas decía "trece" y eran doce.
  Verificado con `npm run hilo`, `npm run build` y en un navegador a 1248 y a 390 px de ancho.

### 02/11/2026 — Revisión del trader DeepSeek (skill 0001), antes de que arranque

Code review, revisión de seguridad, simplificación y dependencias sobre todo lo del día.
**Seguridad: nada explotable.** **Code review: 10 hallazgos, los 10 arreglados**, con tests
nuevos que fallan con el código anterior (verificado):

1. La primera decisión también espera a las 16:30 de NY. Antes arrancaba al instante: veía los
   ETFs con la sesión abierta y dejaba más de 26 h hasta la segunda (falsa alarma de SLO-1).
2. Las predicciones de ETFs de sábado, domingo y feriados no se guardan: resolvían contra el
   mismo cierre que la del viernes y se contaban tres veces en el criterio principal.
3. Los avisos (sin clave, sin saldo, tope del mes) no gastan los 3 intentos del día.
4. Una decisión válida que llega en la ronda que cruza el tope de $0,25 ya no se tira.
5. El Telegram del día no muestra un capital calculado con un precio faltante.
6. La sesión de referencia de un ETF sale del último cierre real, no de una barra vacía.
7. El capital y los costos de la consigna salen de sus constantes (el texto quedó idéntico).
8. `status` ya no pinta en rojo para siempre a "comprar y esperar", que decide una sola vez.
9. El reset del 02/11 no hace nada si ya se aplicó: re-correrlo vaciaba el experimento.
10. Menos llamadas a Yahoo: una respuesta se reusa un minuto y no se piden barras de órdenes
    que todavía no pueden ejecutarse (hasta ~16 pedidos menos por decisión, menos 429).

Simplificación: un solo `core.faltantes()` en vez de cinco copias del chequeo, y `status` y el
resumen semanal usan las consultas del trader en vez de repetirlas. El pre-registro se
corrigió en los puntos 1 y 2, antes de la firma. Dependencias con CVE: aiohttp 3.14.1 → 3.14.5,
cryptography 48.0.1 → 50.0.2 (versión mayor; la usa solo ccxt, firma probada), certifi →
2026.10.23. `pip-audit`: limpio. Quedan 9 errores de mypy en `tools/` que ya estaban.

### 02/11/2026 — Costos de operación revisados: el trend cobraba la tarifa de futuros

Se verificó cada costo contra su fuente. **Al día**: DeepSeek (`infra.yaml` coincide con la
página oficial de precios, incluida la mitad de precio fuera de hora pico y los $0,75 por mil
búsquedas o lecturas), Binance spot (0,10%) y futuros (0,05%), y
los del trader DeepSeek (cripto 0,12%, ETFs 0,05% por lado).

**Corregido**: el trend opera SPOT pero cobraba `TAKER_FEE`, el fee de FUTUROS: 0,07% por lado
en vez de 0,12%. Venía de la estrategia de funding y lo arrastraban el bot (`src/trend/live.py`),
el replay y el default de `simlab.py`. Ahora el bot cobra `TrendExecutor.COSTO_POR_LADO`, el
replay lo importa de ahí y `tests/test_trend_loop.py` falla si vuelve el de futuros.

- **El backtest del patio también usó 0,07%** y se deja así: es la referencia congelada de lo
  que se validó. El replay compara decisiones contra él con SU costo (comparar a tarifas
  distintas separaría las curvas por la tarifa) e imprime aparte lo que rinde con el real.
- **Cuánto cambia**: con 10,2 veces el capital operado por año, el replay da **CAGR 32,7% en
  vez de 33,3% (−0,7 puntos)**, peor caída 24,2% en vez de 23,9%. Las señales siguen 2409/2409
  idénticas. El veredicto no cambia: a costos x5 ya rendía 27,9%.
- **El candidato cripto + tradicional** también cobró 0,07% en cripto. Su ataque H ya lo
  cubría: con los costos al triple, la caja cripto pasa de 40,0% a 39,0%.

### 02/09/2026 — Auditoría de disciplina: dos hallazgos en las superficies que se miran

Auditoría completa (mandamientos, tests, VPS, DB, docs, examen). El proyecto pasó los
chequeos estructurales: 0 IPs hardcodeadas, 0 `except: pass` silenciosos nuevos (los 7
que hay son `TimeoutError`/`CancelledError` legítimos), 0 scripts sueltos en la raíz, 0
archivos temporales, migraciones alineadas con el schema del VPS, parámetros del trend
coincidiendo con la doc. Dos hallazgos reales, ambos del patrón "la herramienta asume ≠
el bot hace" (quinta y sexta aparición):

1. **El signo de pregunta.** El loop de trend decide 1 vez por día y toma 23 snapshots
   más "para el gráfico". Esos 23 se guardaban SIN la decisión → **607 de 644 filas (94%)
   con `signals`/`vol_scale`/`realized_vol` en NULL**. El latido semanal de Telegram y el
   panel "¿Dónde está la plata?" leen el ÚLTIMO snapshot, así que 23 de cada 24 veces
   caían en una fila vacía y publicaban **"COMPRADO en ?"**. Así salió el mensaje del
   domingo 30/08. Arreglado en `src/trend/loop.py` (el loop recuerda la decisión del día),
   desplegado al VPS, y las 607 filas viejas rellenadas con
   `migrations/data/2026_09_02_backfill_trend_snapshot_decisions.py` (idempotente,
   reconstruye desde `trend_signals` sin inventar nada). El panel ahora dice
   **"COMPRADO: BTC + ETH (85% del capital)"**.

2. **El verificador que no verificaba.** `tools/analysis/trend_replay.py` — la pieza que
   ARCHITECTURE.md E1 nombra como la razón por la que los parámetros viven en el código —
   lee la **DB local**, que estaba congelada en el **07/08**. Seguía imprimiendo
   "PARIDAD OK" y "VEREDICTO: el bot es la estrategia validada" **sin cubrir ninguno de
   los 26 días que el bot llevaba operando**, y su bloque "ESTADO HOY" decía `AFUERA`
   mientras el bot estaba comprado desde el 21/08. Un OK que no verifica tranquiliza sin
   verificar, que es peor que un error. Arreglado: candado de frescura que reusa
   `TrendExecutor.MAX_STALENESS_DAYS` (no lo repite: lo importa), veredicto acotado a la
   fecha que cubre, y el bloque de estado renombrado cuando los datos están viejos.

**Paridad re-verificada con la DB local backfilleada: 2378/2378 señales idénticas en BTC
y ETH, 0 días de diferencia.** El estado que calcula (comprado, exposición 82%) coincide
con el bot vivo (85%). El CAGR de referencia del backtest se movió de 32,0% (07/08) a
30,1% (02/09) al incorporar 27 días más — es la misma estrategia sobre una película más
larga, y está documentado como tal.

**Correcciones de documentación** (todas verificadas contra la fuente):
- El `.tex` arrancaba describiendo la estrategia de funding **en presente** durante 3.400
  líneas antes de mencionar la que corre. Ahora tiene un aviso de estado al principio y
  las 4 secciones de entrada marcadas como "Estrategia histórica".
- **La instrucción de la API key estaba invertida**: decía "Enable Futures sí / Spot no",
  correcto para el bot muerto y exactamente al revés para el que corre (que compra spot).
  Si el autor la seguía al pasar a real, creaba una key incapaz de operar la estrategia.
- El pendiente "cambiar el password default de Grafana" ya estaba resuelto hace tiempo.
- 27% → 29% de probabilidad de terminar negativo (la fuente, `patio_de_recreo/HALLAZGO.md`,
  dice 29%).
- Conteo de tests del README: 231 → 244.
- El examen (`examen_proyecto.tex`, gitignoreado) estaba congelado al 13/06: no cubría el
  patio de recreo, el trend, el veredicto del carry ni la auditoría. Actualizado.

**Verificado y sano**: VPS activo sin reinicios no planificados, 753/961 MB de RAM,
healthcheck 7/7 OK, cron del healthcheck y del latido semanal corriendo, backups al día,
suite 241 → 244 tests (3 nuevos, uno verificado a mano contra el bug reintroducido).

**Sigue pendiente**: el swap del VPS (requiere root — ver arriba).


### 06/08/2026 — Análisis de los 54 días del carry + fixes de Grafana

El autor preguntó cuánto tiempo llevaba corriendo sin tocar nada y qué resultados dio. Se verificó
todo empíricamente contra la DB del VPS (no contra lo que dicen los docs):

- **54 días exactos sin intervención** (13/06 13:18 UTC → 06/08 21:29 UTC), sin gaps de operación
  (el hueco máximo entre snapshots fue 3h13m). Resultado y causa raíz: ver "🔴 Veredicto del carry" arriba.
- **Simulación comparativa** (scripts efímeros, no versionados): universo 36 vs 8 pares × exposición
  1.0 vs 0.5, sobre DB local 2019-2026/06 y DB del VPS 2020-2026/08. Confirmó que el 2.6% observado
  es coherente con el universo de 8, no con el de 36.
- **Corrección metodológica del EXP-03**: el reporte dividía el APY neto por 2 para ajustar por
  capital, lo cual también divide los costos (que se pagan enteros). El modelo correcto aplica el
  funding a media exposición y los costos completos → mediana **7.95%**, apenas por debajo del piso
  de 8% que el propio pre-registro había firmado. La diferencia con el ÷2 simple resultó chica
  (7.95% vs 8.27%) porque hubo pocas rotaciones.
- **3 fixes del dashboard de Grafana del carry** (commit `f955b0c`): el panel "¿Está todo bien?"
  mostraba *No data* aunque la query devuelve `TODO BIEN` (el stat tenía `reduceOptions.fields=""`
  y Grafana reduce solo campos numéricos; la columna es texto) → fijado a `fields="estado"`; rango
  por defecto 7d → 90d (no alcanzaba a mostrar el experimento); "Funding acumulado" compartía eje
  con el equity ($3.83 contra $1000, se veía plano en cero) → eje derecho con label y color propios.

### 13/06/2026 — Carry delta-neutral implementado y desplegado en paper

El autor pidió, con server pago por 1-2 meses, dejar el único sobreviviente (carry, EXP-03) corriendo en vivo (paper) para ver su rendimiento real. Se construyó como módulo operable respetando ARCHITECTURE.md:

- **Backups previos**: `backups/backup_local_pre_carry_*.sql.gz` (84M) y `backup_vps_pre_carry_*.sql.gz` (38M).
- **Módulo `src/carry/`** (autocontenido, NO toca el bot de funding): `core.py` (lógica pura: decide entrar/rotar/salir por funding 30d settled con histéresis de costo de rotación 0.38%), `live.py` (CarryExecutor 2 patas long spot + short perp; paper con precios reales spot+perp y funding settled de DB; live con apertura atómica que revierte una pata si la otra falla), `portfolio.py`, `loop.py`. Entry point `src/carry_main.py`.
- **Schema**: migración `e4f5a6b7c8d9` → tablas `carry_positions` + `carry_snapshots` (propias, no ensucian `trades`).
- **Config**: `fees.spot_taker_pct: 0.10` en infra.yaml; sección `carry.enabled: true` en user.yaml. `src/main.py` ahora tiene un selector: si `carry.enabled`, delega a `carry_main` (el systemd ejecuta `python -m src.main` y no se puede cambiar sin root — sudo de $VPS_USER restringido por la auditoría del 29/05; `src/config.py` ahora carga la sección carry).
- **Tests**: `test_carry_core.py` (13) + `test_carry_executor.py` (4). Suite 199/199.
- **Reset versionado** `2026_06_13_reset_for_carry_start.py` (idempotente, TRUNCA estado de ambas estrategias, NO toca datos de mercado). Aplicado en local y VPS con dry-run previo.
- **Deploy**: código + migración (alembic head en VPS) + restart. **Día 0: posición BTC abierta** ($500/pata, base spot-perp -0.05%), $1000 inicial, cobrando funding cada 8h. Servicio `active`.
- **Observabilidad** (mismo día): dashboard de Grafana propio del carry + 2 instancias separadas (carry `localhost:3010` / legacy futuros `localhost:3011`, cajas intercambiables) + check del carry en healthcheck (7/7 OK en VPS). Provisioning viejo unificado archivado como `grafana/_provisioning_legacy_unificado`.

### 12/06/2026 — Serie de experimentos post-campaña: tesis predictiva muerta 3 veces, carry vivo

Orden del autor del 11/06 ("hacé las 4 cosas en orden, una atrás de la otra, guardando conclusiones ORDENADAMENTE"). Todo con criterio de muerte pre-registrado y commiteado ANTES de correr (regla: no se renegocia tras ver números). Expediente: `reports/experimentos/README.md` + archivos 01/02/03.

- ✅ **Punto 4 primero (saneamiento VPS)**: deploy de código + deps con CVEs (aiohttp 3.14.1, cryptography 48.0.1), reparación de funding del VPS contra la API oficial (1.330 updates + 83 inserts + 8 fantasmas borrados, backup en tabla), bot a **modo recolector** (`max_open_positions: 0`), healthcheck 6/6 verde con el candado DB==oficial.
- ✅ **EXP-01 percentil por par**: implementado `per_pair` en fit/classify (+7 tests), sweep 8.768 configs × 3 direcciones, walk-forward estricto. Screening: long/both 0 configs sobre el piso; short_only con familia borderline (esquina de grid SL3/TP4 + duplicado degenerado). Desempate de splits: el óptimo salta de zona (A: P88-92/lb3-6/TP6-14 → B: P95/lb2/TP8). **MUERTO.**
- ✅ **EXP-02 funding+OI**: backfill de OI histórico desde Vision metrics (1.336.102 filas, dic21-26, 36 pares, tabla `open_interest_hist`), filtro `--oi-min-delta` (+5 tests, suite 182). Screening: oi2/oi5 mejoran la base +0.2/+0.4 (criterio ≥+0.10) — la hipótesis era correcta. Splits: salto de zona en ambos y la familia de oi2 cae de 600 trades (22-23) a 50 (24-26). **MUERTO — la ineficiencia fue arbitrada.**
- ✅ **EXP-03 carry delta-neutral**: prototipo `tools/analysis/carry_prototype.py` (rotación con costos 4 patas 0.38%). Por año 2020-2026: todos positivos, mediana 16.5% (real ~8-11% por capital en 2 patas). Stress: costos x3 sigue positivo, bootstrap 5.000 años → 0% negativos, maxDD -1.46%. **PASA — plan B documentado.**
- ✅ **Justificación del fallo + camino**: `Alternativa/PLAN.md` (luego `Alternativas/`) — la cuenta de edge/mes que no cierra y 3 mecánicas candidatas no validadas.

### 11/06/2026 — Campaña de re-derivación completa: el edge no existe bajo simulación honesta

Plan aprobado por el autor la noche del 10/06 ("corregir las fuentes de verdad primero, derivar parámetros sobre la base corregida — no optimizar un sistema defectuoso"). Ejecutado de punta a punta en la noche:

- ✅ **Fase A — Universo por mérito**: filtros reales contra Binance (top 150 escaneados + 3y historia vía API + $20M vol). 19→**36 pares**: sale ENJ (volumen $3.7M), entran 18 (SUI, UNI, ATOM, XMR, APT, ARB, OP, 1000PEPE, etc.). `pairs.yaml > approved` re-derivado y documentado como proceso repetible.
- ✅ **Fase B — Datos sanos**: funding settled OFICIAL 2019-2026 para los 36 (96.910 settlements insertados + 103 corregidos, además de los 1.031 de la auditoría); velas 1h completas (Vision + gap de junio vía ccxt); verificación por par.
- ✅ **Fase C — Sweep direccional flexible**: `sweep_grid.yaml` con un grid POR DIRECCIÓN + guía de rangos comentada; `--direction`; `short_only` nuevo en señales (primera vez que el SHORT se examina aislado); columna `direction` en CSV/DB; 5 tests nuevos (suite 165→170).
- ✅ **Fase D — Campaña**: 3 períodos en paralelo × 3 direcciones, walk-forward estricto, 8.768 configs c/u, 4,2h. CSVs en `reports/sweeps/sweep_results_20260611*.csv`.
- ✅ **Fase E — Candados regenerativos**: validación fees/min_notional vs exchange al arranque (alerta + fallback al config); spot-check horario de funding DB vs API oficial en healthcheck; panel Grafana "¿Está todo bien?" (verde/rojo); fix crash cp1252 de healthcheck/status en Windows; pip-audit → **2 CVEs reales en aiohttp parcheados** (3.13.5→3.14.1) + pip 26.1.2; ccxt sin CVE queda pineado.
- ✅ **Herramientas para el futuro**: `tools/analysis/golive_criteria.py` (criterios derivados por bootstrap de pool nulo + MC — sin números mágicos); script de reset fresh-start del VPS versionado.
- 🔴 **Fase F — Resultado del análisis**: detalle en `reports/sweep_summary.md`. Config vigente PF 0.85 honesto (pierde); mejor LONG 1.02-1.19 inestable; mejor SHORT 1.18-1.21 con zona óptima que salta de período en período; both no suma. **Ningún candidato cruza PF 1.3 con estabilidad.**
- ⏸ **Fases F2-F4/G1/H — NO ejecutadas a propósito**: stressear/efectivizar/deployar un candidato que ya murió en el filtro de PF/estabilidad sería optimizar ruido. El VPS quedó como estaba (paper P12, código viejo) hasta la decisión estratégica.

**Lección madre**: tres bugs chicos y coherentes entre sí (SL dormido en backtest + funding-predicción en el collector + SHORTs fantasma en el stress test) fabricaron durante meses la ilusión de un edge de PF 1.5-1.75 que nunca existió. Ninguno era visible mirando una sola pieza: solo aparecieron cruzando herramienta contra herramienta contra fuente oficial. El costo de no testear las COSTURAS entre mundos (backtest/vivo/datos) fue todo el experimento.

### 10/06/2026 — Auditoría integral del proyecto (docs + 98 .py + DB empírica): 15 fixes commiteados

Auditoría completa pedida por el autor: toda la documentación, cada archivo .py, integración entre módulos y verificación empírica contra la DB local, el VPS (vía túnel) y la API oficial de Binance. Suite 163 → **165 tests OK**. Los 3 hallazgos GRAVES comparten el patrón de la Fase B: "lo que la herramienta asume ≠ lo que el bot hace".

**GRAVES (los tres con fix commiteado):**
- ✅ **El backtest desactivaba el SL durante el min_hold** (`engine.py`): el `continue` del min_hold estaba antes del chequeo de SL, así que el simulador aguantaba caídas ilimitadas las primeras 8h — exactamente la alternativa que CLAUDE.md documenta como RECHAZADA. El bot vivo ejecuta SL siempre (blindado por test_exit_logic). Todos los números de referencia son cota optimista → re-sweep pendiente. 2 tests nuevos blindan la paridad (`tests/stress/test_engine_sl_semantics.py`).
- ✅ **El collector vivo guardaba PREDICCIONES de funding, no tasas liquidadas** (`collector/funding.py`): fetch_funding_rate (premiumIndex) devuelve la predicción en curso con timestamp del próximo settlement; con ON CONFLICT DO NOTHING quedaba congelada la primera predicción (~8h antes, la de mayor error). Verificado contra la API oficial: NINGÚN valor del collector vivo coincidía con el settled. Fix: fetch_funding_rate_history (settled) + DO UPDATE + timestamp redondeado al minuto. Script de reparación versionado y aplicado en LOCAL (1.031 valores corregidos + 370 settlements faltantes insertados, backup en `funding_rates_pred_backup_20260610`). VPS pendiente (decisión de deploy).
- ✅ **El Monte Carlo modo bloque simulaba SHORTs fantasma** (`monte_carlo.py`): no pasaba `long_only`, así que con sweep_best long-only el pool incluía todas las señales SHORT arriba de P75 — trades que el bot jamás opera. La tabla que decidió el sizing 3×30% del 08/06 se calculó con ese pool → re-correr.

**MEDIOS (todos arreglados):**
- ✅ Resumen diario de Telegram descontaba fees DOS veces (pnl_usd ya es neto — verificado empíricamente contra trades del VPS). Subreportaba PnL y contaba ganadores chicos como perdedores.
- ✅ Crash de un loop → exit 0 → systemd (`Restart=on-failure`) NO reiniciaba el bot. Ahora re-lanza la excepción.
- ✅ El refresh de whitelist del collector era un no-op (lru_cache sin reload + lista capturada por los loops).
- ✅ `live_prices` se refrescaba 2 veces por ciclo (16 requests en vez de 8 — bloque serial duplicado).
- ✅ `sig_id_map` linkeaba trades a señales VIEJAS (dict construido en orden DESC).
- ✅ El bot vivo seguía cargando pandas vía `ml/scorer.py` (el lazy-import del 29/05 quedó a medias).
- ✅ discovery/pair_ranking/backtest_single leían la config de sweeps DESCARTADOS (`ORDER BY score` sobre la tabla acumulativa) + lookback hardcodeado 3 + sin long_only.
- ✅ `manual_trade close`: fees hardcodeados 0.08% (real 0.14%) + notional como stake.
- ✅ Healthcheck: cada alerta venía rodeada de "Bot INICIADO/DETENIDO" espurios (`announce=False` nuevo).
- ✅ Gap detector de `rolling_cumulative` nunca detectaba 1 lectura faltante (umbral un intervalo de más).
- ✅ `percentile_compare.py` roto (db.close inexistente) + whitelist hardcodeada VIEJA (BULLA/RUNE/etc).
- ✅ Menores: trainer ML doble descuento, sweep contaba trades end_of_data por fold, btc_regime no registraba cruces sin notifier, comentario de strength que mentía, flags `signals_optional` en true sin consumidor.

**Documentado pero NO arreglado (decisión/esfuerzo mayor):** ver "Acciones derivadas de la auditoría" en Pendiente cercano. Además: en modo live los SL/TP se calculan sobre el precio pre-fill (revisar antes de live), `risk_checks` no filtra `is_paper` en conteos, y el `.tex` tiene secciones con datos viejos (embudo dice 2 slots, criterios de live desactualizados, scripts `run_*.py` que ya no existen).

### 08/06/2026 — Sizing 3×30%, Monte Carlo reescrito (modo bloque), git local, docs sincronizados

Sesión grande de calibración de riesgo + observabilidad del stress testing + tracking.

- ✅ **Sizing cambiado a 3 slots × 30%** (90% exposición, 10% reserva). Antes: 2 slots × 30% (60%, dejaba 40% ocioso). Se cerraron las 3 posiciones abiertas (TRX/AAVE/ETH, neto +$6.97) y se reinició el bot. Config en `user.yaml`. Verificado en VPS, bot `active`.
- ✅ **Monte Carlo reescrito con modo bloque** (`tools/analysis/monte_carlo.py`): el modo viejo (trades sueltos) NO modelaba concurrencia de posiciones ni clustering de SL → subestimaba el DD por partida doble (decía 7.9%, real 13.9%). Nuevo `--mode block` (default) samplea ventanas temporales contiguas + aplica el sizing real (cap + slots). `--mode trade` conserva el viejo como cota optimista. Las 4 funciones puras viejas intactas (15 tests pasan). **El cambio a 3×30% se decidió con la tabla de este modo nuevo** (3×30% punto dulce vs 33% muy cerca del CB vs 50%×2 peor en todo).
- ✅ **git init LOCAL** (sin GitHub). Primer commit + commits incrementales. `.gitignore` excluye `.env`, `.venv`, logs, backups/dumps `.sql.gz`, CSVs de reports. Verificado que `.env` real NO se trackea. Regla "commitear cada cambio" en CLAUDE.md (mayúscula) y MEMORY.md.
- ✅ **Docs sincronizados con P12 long-only**: barrido del `.tex` (sizing, fórmula de strength sin SHORT, mecánica funding long-only, PF ~1.75, TP 10%, Monte Carlo modo bloque) + CLAUDE.md + README.md actualizados. Backup `docs/guia_alpha_bot.tex.bak_p12_20260608`. Las menciones históricas de P15/P75 y P15/P97 se conservaron (verdad del pasado); solo se corrigieron las que afirmaban el presente.

### 08/06/2026 — Fase B: auditoría de sizing/riesgo (3 hallazgos arreglados)

Auditoría del camino completo sizing/riesgo en el código vivo (`compute_stake`, `risk_checks`, `exit_loop`, `portfolio`, `executor`), buscando desajustes "lo que el código/test asume ≠ lo que el bot hace de verdad" — el patrón que rompió el Monte Carlo. Encontrados 3, todos arreglados:

- ✅ **HALLAZGO 1 (grave) — `portfolio.init()` usaba notional, el resto usa stake real.** `init()` reconstruía el cash con `entry_price * quantity` (notional), mientras `get_open_trades` y `get_equity` usan `stake_usd` del metadata. En 1x coinciden (bomba dormida), pero son dos fuentes de verdad para el mismo número — idéntico al patrón del Monte Carlo. Fix: `init()` ahora lee `stake_usd` del metadata con fallback a notional + warning (igual que `get_open_trades`). Tests nuevos en `test_portfolio_accounting.py` que validan la propiedad (stake gana sobre notional cuando difieren).

- ✅ **HALLAZGO 2 (menor) — el cap de sizing usaba `equity` congelado en el ciclo.** `exit_loop` calculaba `equity` una vez antes del loop que abre varios trades; el cap `0.30 × equity` y los risk checks usaban el mismo valor para los 3. Fix: tras cada apertura se descuenta el fee del `equity` local (`equity -= stake * fee_frac`), sin re-query (el stake sale del cash pero entra como posición → neto cero salvo el fee). Mantiene cap y drawdown checks consistentes.

- ✅ **HALLAZGO 3 (menor) — drawdown checks con equity congelado.** Mismo origen que el #2; el fix del equity local lo cubre (los risk checks del 2º/3º trade del ciclo ahora ven el equity ajustado).

- 🟢 **Confirmados SANOS**: el hard cap del executor (`stake > equity` → rechaza), y `compute_stake` coincide exactamente con el Monte Carlo modo bloque.

**Deploy**: `portfolio.py`, `exit_loop.py`, `monte_carlo.py` subidos al VPS, bot reiniciado 19:57 UTC. Verificado en vivo: 3 posiciones × $295.33 (30% c/u), 90% expuesto / 10% reserva, cash reconstruido correcto. 163 tests OK (160 + 3 nuevos).

### 07/06/2026 — Chequeo de salud del VPS post-reset + limpieza de IP en docs

Verificación de rutina del estado del bot tras la migración a P12 long-only, y saneamiento de seguridad de la documentación.

- ✅ **Chequeo de salud del VPS (`tools.ops.status`)**: bot sano. Proceso `alpha-bot.service` activo desde 07/06 11:49 UTC, modo PAPER. **Las 4 tablas frescas** (funding_rates, open_interest, candles, signal_rankings) — el collector está completo, no hay zombie. Circuit breaker OK, sin alertas de healthcheck en 24h.
- 📊 **Estado del experimento P12 (día ~3)**: equity ~$959, PnL −$40.96, drawdown 4.72% desde peak $1006.60. Ruido normal a 3 días, dentro de lo esperado. 2 posiciones LONG abiertas (AAVE, TRX). **CRV freezeado** (5 SL, 2 días congelado) — el sistema de freeze funcionó como debe; es lo que aparece en el panel "Pares en Juicio" de Grafana. En ventana de poder descongelar (>24h) si precio/funding/volumen se normalizan.
- ✅ **Limpieza de IP del VPS en documentación**: la IP pública estaba en texto plano en `CLAUDE.md` (6 veces), `README.md` (33) y se habían filtrado 5 apariciones en `docs/guia_alpha_bot.tex` (sección Fase 1 de monitoreo, agregada después de la auditoría de seguridad del 21/04). Reemplazadas todas por `<VPS_IP>` / `<VPS\_IP>`. El `.tex` es el doc que se comparte como PDF, así que esto cierra el agujero que la auditoría del 21/04 quería evitar. **`scripts/vps_tunnel.ps1` NO se tocó** (necesita la IP real para conectar; es código, no doc).

### 04/06/2026 — Migración a P12 long-only (cambio de estrategia)

La decisión más grande del proyecto: **el bot dejó de operar SHORTs.** Cumple además el pendiente viejo de "re-correr el sweep estricto con fees corregidos" — se corrió, y dio un óptimo distinto.

- ✅ **Split temporal** (lo que pedía el infobox de la sección walk-forward del `.tex`): se corrió el sweep estricto por separado en 2020–2022 y 2023–2026. **Mató a la estrategia LONG+SHORT**: el P_short se fugaba al borde del grid (65/85/75 según el tramo), sin punto dulce estable. Con fees corregidos, el PF de la estrategia completa caía a 1.2–1.3 en el período reciente.
- ✅ **Sweep long-only**: sacar el SHORT subió el PF de ~1.33 a ~1.75 y bajó el drawdown a la mitad. No fue afinar — fue quitar una parte rota.
- ✅ **Óptimo nuevo P12 long-only**: lb4 (32h), SL 1.5%, TP 10%, hold 48/8. P12 elegido entre P10/P12/P15 por **estabilidad** (único cuyo PF SUBE en el período reciente: 1.61→1.75; PF_std más bajo 0.93), NO por el delta de PF (que cae en el ruido).
- ✅ **Sizing 30%**: se descubrió que `compute_stake` ignoraba el cap `max_position_pct` y deployaba ~100% del equity. Se aplicó el cap real (30%). El drawdown del peor 5% en simulación baja de 12.85% a 7.89%.
- ✅ **Cambios de código**: signal_loop filtra señales SHORT si `long_only`; grid del sweep ahora editable en `config/sweep_grid.yaml`; `tests/` reorganizado en `health/` y `stress/`. 160 tests OK.
- ✅ **Reset del VPS** vía script versionado `migrations/data/2026_06_04_reset_vps_for_p12_longonly.py`. DB virgen, balance $1000. Experimento de 9 días con P15/P75 (23 trades, NO muestra relevante) archivado en LOCAL como `*_9d`. Backup en `backups/backup_pre_reset_9d_*.sql.gz`.
- ⚠️ **Es hipótesis a validar en paper forward**, no verdad sellada. El examen limpio que queda es el futuro (paper con P12). Si el PF se desploma <1.3 sostenido, la lectura sería que el edge long-only también era artefacto del backtest. Documentado en CLAUDE.md ("Caso de Estudio: Migración a long-only P12") y en el `.tex` (sección `sec:caso-p12-longonly`).

### 29/05/2026 — Quinta auditoría: seguridad

El autor pidió auditoría de seguridad. Cubrí: secretos, configuración del VPS, exposición a internet, SQL injection, dependencias con CVE. 4 fixes aplicados, 2 evaluados y descartados con justificación:

- ✅ **HIGH — Permisos del `.env` del VPS eran 644 (legible por cualquier usuario del sistema)**. Fix: `chmod 600 $VPS_DIR/.env`. Aunque hoy el VPS tiene un solo usuario, agregar otro servicio en el futuro sin esto leería el password de Postgres y el bot_token.
- ✅ **HIGH — `$VPS_USER` tenía `NOPASSWD: ALL`**. Cualquier compromiso de la clave SSH significaba control total del VPS. Fix: borrar `/etc/sudoers.d/$VPS_USER` y reemplazar por `/etc/sudoers.d/$VPS_USER-alpha-bot` que solo permite `systemctl start/stop/restart/status alpha-bot`, `daemon-reload` y `journalctl -u alpha-bot`. **Aviso operativo**: para administrar el VPS (`apt`, etc), ahora se requiere acceso por consola web de DigitalOcean o agregar clave SSH a `/root/.ssh/authorized_keys`.
- ✅ **MEDIUM — `requirements.txt` usaba `>=` sin pin exacto**. Fix: pin exacto con `==`, regenerado de `pip freeze`. Reproducibilidad garantizada.
- ✅ **MEDIUM — Dependencias desactualizadas**. Fix: `cryptography 46.0.7 → 48.0.0`, `certifi 2026.2.25 → 2026.5.20`, `urllib3 2.6.3 → 2.7.0`, `requests 2.33.1 → 2.34.2`, `idna 3.11 → 3.17`. Aplicado en LOCAL y VPS. NO actualicé ccxt (4.5.47 → 4.5.56) porque toca el exchange y prefiero validarlo en una sesión donde haya tiempo de probar. Tests 151/151 OK.
- ✅ **LOW — f-string SQL en `tools/ops/_common.py`**. No era inyectable (input venía de allowlist hardcoded), pero patrón contagioso. Fix: agregado validador `_is_safe_sql_identifier` y `_is_safe_sql_where_clause` con allowlist explícito.
- ❌ **MEDIUM — fail2ban**: descartado. Con SSH solo por clave + `PasswordAuthentication=no`, los intentos de fuerza bruta no entran nunca. fail2ban serviría solo para reducir ruido en logs, no para proteger acceso. Costo no justifica beneficio.
- ❌ **MEDIUM — Cambiar puerto SSH**: descartado. Mismo razonamiento. Si cambio sale mal me quedo afuera del VPS. Riesgo > beneficio.

**Pendiente para antes de live**: revisar y actualizar ccxt cuando haya tiempo de probar; ejecutar `pip-audit` periódicamente para detectar CVEs nuevos.

**Bot reiniciado**: 17:34 UTC con dependencias actualizadas. 151/151 tests OK.

### 29/05/2026 — Cuarta auditoría: calidad del código y huella de memoria

El autor preguntó "¿el código está prolijo o es un choclo?" y "¿es respetuoso con la memoria?". Audit empírico:

- ✅ **Código**: ningún archivo monstruoso (el más grande es `sweep.py` con 744 líneas, casi todos están entre 200-400). Estructura por intención clara. Naming honesto. Raíz limpia. Por encima del promedio de bots personales. NO es choclo.
- 🟡 **Memoria del bot en VPS**: 414 MB de RSS = 42% del VPS (961 MB). Ajustado pero no crítico. Sin swap (lo que es bueno: evita gasto del SSD). *(Nota 09/09/2026: el VPS ya tiene 2 GB de swap. Esta línea describe el estado de mayo y se deja como registro.)*
- ✅ **Fix arquitectónico**: `src/signals/funding_rate/__init__.py` re-exportaba funciones del módulo backtest, lo que cargaba pandas al arrancar el bot vivo. Pandas NO se usa en producción (solo en backtest/sweep/monte_carlo/ML local). Fix: lazy import vía `__getattr__`.
- ⚠️ **Ahorro real menor al estimado**: medición inicial post-restart mostró 276 MB (-138), pero estabilizó en 388 MB después del primer signal cycle. **Ahorro real sostenido: ~26 MB, no 138**. Documentado en `.tex` como lección sobre cómo no medir RAM post-restart.

**Total final 29/05/2026: 20 hallazgos detectados, 15 arreglados, 3 LOW documentados, 2 falsas alarmas**. Bot estabilizado en 388 MB de RSS, ~40% del VPS.

**Recomendación**: si pasás a live, considerar upgrade a droplet 2 GB de DigitalOcean (~$6/mes adicionales) para tener margen ante picos raros.

### 29/05/2026 — Tercera auditoría: cobertura completa del proyecto

El usuario pidió que no se asuma "todo bien" en archivos sin revisar. Audit a: `circuit_breaker.py`, `frozen_pairs.py`, `liquidity.py`, `daily_summary.py`, `signal_loop.py`, `sensors/` (3 archivos), `collector/` (5 archivos). 4 hallazgos arreglados, 3 documentados como bajos.

- ✅ **#15 HIGH — `daily_summary` no descontaba fees del PF**: el resumen diario por Telegram mostraba PF inflado porque usaba `pnl_usd` bruto. Fix: usar `pnl_usd - fees_usd` en todas las métricas del resumen.
- ✅ **#16 MEDIUM — `daily_summary` contaba "wins" antes de fees**: un trade con +$0.10 bruto y $0.22 de fees aparecía como ganador. Fix: filtrar por neto.
- ✅ **#18 MEDIUM — `btc_regime` usaba `MAX(close)` en lugar del close real del día**: introducía un sesgo alcista persistente en la SMA-200, retrasando/adelantando cruces. Fix: `DISTINCT ON (DATE) ORDER BY timestamp DESC` para tomar el close de la última candle horaria del día.
- ✅ **#19 MEDIUM — `macro_calendar` hardcodeaba UTC-4 ignorando DST**: 4 meses al año (nov-mar) los eventos macro tenían horario equivocado en 1h. Fix: usar `zoneinfo.ZoneInfo("America/New_York")` con fallback a UTC-4 por compat.
- 🟢 **#20, #21, #22 LOW** — Acoplamiento implícito de configs, estado global de módulo en `_alerted_48h`, race teórica en `circuit_breaker.init_from_db`. Documentados, no urgentes.

**Tests**: 151/151 OK. **Deploy**: 06:36 UTC.

### 29/05/2026 — Segunda auditoría: 5 hallazgos adicionales arreglados

Después del bot quedar corriendo limpio, el usuario pidió revisar más áreas. Audit a executor, exit_loop y risk_checks. Encontré 5 más, todos arreglados:

- ✅ **#8 MEDIUM — Backtest asumía maker en entry, live usa taker**: `engine.py` cobraba 0.04% al entrar (maker+slippage) cuando el live siempre abre con `create_market_order` (taker). Fix: entry usa taker. Round trip real del backtest: 0.14% (era 0.11%). Otro pequeño inflado del PF que cae con esto.
- ✅ **#9 HIGH — `live_prices` solo se actualizaba para pares con trade abierto**: Grafana mostraba precios viejos para el resto de la whitelist. Fix: el signal cycle ahora refresca live_prices para los 8 pares cada hora.
- ✅ **#10 MEDIUM — Trades `end_of_data` distorsionaban PF del backtest**: posiciones forzadas a cerrar al final del dataset entraban en métricas. Fix: `compute_metrics` los excluye explícitamente.
- ✅ **#13 MEDIUM — Fallback peligroso en `get_open_trades`**: si metadata no tiene `stake_usd` cae a `entry_price * quantity` (notional). Fix: warning explícito en lugar de fallback silencioso. Hoy no se ejecuta (DB limpia), pero queda detectado si pasa.
- ✅ **#14 LOW — `get_current_price` caía silenciosamente a candle de DB con hasta 1h de atraso**: SL/TP podía ejecutarse con precio viejo sin avisar. Fix: warning con timestamp en logs.

**Deploy**: scp + restart. 151/151 tests OK. Bot vivo, sin posiciones (recién arrancó hace minutos).

**Impacto neto**: el PF del sweep estricto ahora va a bajar más de lo que estimamos antes — el #8 suma otro ~3% de fees al backtest. Estimación nueva del PF del sweep nuevo (cuando lo corras): **~1.38-1.42**.

### 28/05/2026 (segunda parte) — Auditoría matemática del código del sweep y arreglos

Durante la noche del 28/05 se hizo una auditoría profunda del código matemático del backtest, el sweep y las funciones de signals. Se encontraron 7 hallazgos que arreglé el mismo día:

- ✅ **#1 ALTO — Fees mal documentados**: el código cobraba taker 0.04\% pero Binance Futures USDT-M VIP 0 real es 0.05\% (verificado contra binance.com/en/fee/futureFee + tradersunion + bitdegree). Round trip real: 0.11\%, no 0.08\% como decía el comentario. Fix: corregido en `src/backtest/engine.py` y `config/infra.yaml`. Impacto: el backtest histórico cobraba 25% menos fees de los reales — el PF=1.48 del sweep estricto está ligeramente inflado.

- ✅ **#2 ALTO — Sharpe ratio matemáticamente incorrecto**: calculaba sobre PnL por trade en lugar de returns diarios, y anualizaba con sqrt(365) confundiendo unidades. Fix: reescrito en `src/backtest/metrics.py` para usar returns diarios anualizados con sqrt(252).

- ✅ **#4 MEDIO — Strength LONG vs SHORT en escalas distintas**: con P15/P75, LONG va 0..15 y SHORT va 0..25. El bot priorizaba SHORT por el número absoluto sin normalizar. Fix: nueva columna `strength_pct` en `signal_rankings` (0..1, % del máximo de cada lado). El bot vivo ahora prioriza por `strength_pct`. La strength absoluta se mantiene para retrocompatibilidad. Migración Alembic `d3e4f5a6b7c8`.

- ✅ **#5 MEDIO — Score del sweep arbitrario + bug PF=0**: folds sin pérdidas (`gross_loss=0`) recibían PF=0 en vez de inf, penalizando configs excepcionalmente buenas. Fix: PF=10 (cap razonable) en `tools/periodic/sweep.py`. Además se agregaron tres rankings paralelos (por score, por PF_mean, por consistency) para no depender solo del score heurístico.

- ✅ **#6 MEDIO — Benchmarks silenciosamente mentían**: cuando no había candles dentro del período del bot, devolvían los precios de todo el dataset. Fix: error explícito en `compare_vs_benchmarks` de `src/backtest/metrics.py`.

- ✅ **#7 BAJO — `rolling_cumulative` asumía espaciado regular sin chequear**: si Binance se cayó y faltaba un reading, el cumulative cubría 32h pero el bot lo trataba como 24h. Fix: warning en logs cuando la ventana temporal supera `lookback * 8h + 1h` de tolerancia. Aplicado a llamadas en `live.py` y `backtest.py` pasando los timestamps al cálculo. Backward-compatible (timestamp es opcional).

**Hallazgo #3 NO arreglado**: `searchsorted side='left'` en `global_percentile_of` subestima el percentil con valores iguales. Documentado para revisión futura porque requeriría re-correr el sweep para medir impacto.

**Deploy**: bot del VPS detenido, backup `backups/backup_pre_fixes_20260529_0224.sql.gz`, migración aplicada en VPS, código actualizado, reset de tablas (las 14h iniciales del experimento P15/P75 se descartaron porque eran inconsistentes con la lógica corregida), bot reiniciado 28/05/2026 02:26 UTC.

**Tests**: 151/151 pasan (sin cambios, ningún test debió actualizarse).

**Pendiente**: re-correr el sweep estricto con fees corregidos (~7 horas en local). El PF actual de referencia (1.48) está calculado con fees 25\% menores a los reales, así que el PF honesto va a bajar. No urge — el bot puede seguir corriendo P15/P75 mientras tanto.

### 28/05/2026 — Reset del experimento + arranque del paper con config P15/P75

Decisión tomada al final del día tras revisar los números reales del VPS:

- **Estado del experimento P15/P97 (15/04 - 28/05, 42 días)**: PF=0.864, 105 trades cerrados + 2 abiertos, equity $935.88, DD 14.58% desde peak $1095.60, **0 SHORTs en 42 días** (la config vieja con P_short=97 era tan extrema que no aparecieron señales SHORT en todo el período).
- **Lectura honesta**: el experimento estaba validando media estrategia (solo LONG) contra un backtest sesgado (PF=1.65 con look-ahead bias). Comparar 0.86 vs 1.65 no decía nada útil. Seguir sumando trades a esa configuración no respondía la pregunta que importa para live ("¿este bot anda?"), porque la config vieja igual no iba a operar en vivo.
- **Acción**: reset full + arranque con la config del sweep estricto P15/P75 PF=1.48 (sin look-ahead bias).

Pasos ejecutados:

1. ✅ Bot del VPS detenido con `systemctl stop` (NO graceful — es paper, no había que esperar exits). Las 2 posiciones abiertas se preservaron tal cual estaban (`exit_time=NULL`) en el archivo.
2. ✅ Backup completo del VPS: `backups/backup_pre_reset_20260528_1210.sql.gz` (37 MB).
3. ✅ Espejo final del VPS importado a LOCAL como tablas `*_42d` (107 trades, 2469 signals, 8163 signal_rankings, 2021 portfolio_snapshots, 2 frozen_pairs).
   - **Imprevisto técnico**: el pull `sync_db.py` directo fracasó por (a) migraciones Alembic faltantes en LOCAL (`a1b2c3d4e5f6`, `c2d3e4f5a6b7`) → fix con `alembic upgrade head`; (b) colisión de IDs entre LOCAL y VPS (ambos arrancaban en 1). Solución limpia: restaurar el dump en una DB temporal `alpha_bot_vps_mirror`, renombrar tablas como `*_42d`, dumpear desde ahí, importar en LOCAL, dropear la DB temporal.
4. ✅ Script de reset versionado: `migrations/data/2026_05_28_reset_vps_for_p15p75.py` (idempotente, con `--dry-run`, TRUNCATE de trades/signals/signal_rankings/portfolio_snapshots/frozen_pairs/circuit_breaker_state/healthcheck_alerts).
5. ✅ `config/sweep_best.yaml` actualizado: P_short 97 → 75, header con referencia al sweep estricto y nota explicando el look-ahead bias del viejo.
6. ✅ Bot reiniciado en VPS. Primera signal cycle generó 4 señales LONG (CRV, TRX, XRP, AAVE). Abrió CRV y TRX inmediatamente. Sensor A se disparó (`avg=18.9, neutral → low`) al detectar mercado cargado a LONG.
7. ✅ TRUNCATE adicional de `benchmarks` en VPS (no estaba en el script original — al refrescar Grafana se notó que las líneas BTC/ETH arrastraban historia vieja del 16/04). Después del truncate, el bot lo repuebla solo via `portfolio.take_snapshot()`.

**Expectativas con P15/P75 (sweep estricto, datos honestos)**:

| Métrica | Valor |
|---|---|
| Trades/mes esperados | ~61 |
| PnL/trade (stake fijo $200) | $0.89 |
| Edge por trade | 0.445% |
| % mensual backtest (stake fijo $200 / balance $1000) | +5.4% |
| % mensual estimado con sizing dinámico real (~50% del cash) | +8% a +13% (rango realista, depende de compounding y risk limits) |
| Win rate por trade | 37% |
| Profit Factor | 1.48 |
| Max DD esperado (peor fold) | 14.74% |
| Consistency (folds rentables) | 83% |

**Meses buenos vs malos**: de cada 12, ~10 son rentables (PF > 1.0) y ~2 son perdedores. Un mes "perdedor" no es catástrofe — es un mes con PF < 1.0; el threshold del circuit breaker está en 18%, muy por encima del peor mes histórico (14.74%).

**Estado al final del día (28/05/2026 ~22:30 UTC)**:
- Bot corriendo en VPS con P15/P75.
- 2 posiciones abiertas (CRV LONG, TRX LONG) desde 12:19 UTC.
- Equity $1007, peak $1015.86 (subió un poco y volvió), DD intra-día 0.86%.
- Día 1 del nuevo experimento. Criterios para pasar a live (30+ trades, PF > 1.3, edge > 0.5%, MaxDD < 18%) **se cuentan desde acá**, no acumulando con los 107 del experimento viejo.

### 28/05/2026 — Arreglo de los 7 hallazgos de la auditoría crítica

Después del examen sorpresa del 27/05, quedaron 7 hallazgos con severidad (4 ALTO + 3 MEDIO) que NO se habían arreglado. Se priorizaron y se arreglaron todos:

- ✅ **#1 ALTO — N+1 query en `_load_cumulative` (`src/signals/funding_rate/live.py`)**: `_load_cumulative` hacía una query SQL por cada par. Con 8 pares de la whitelist, eran 8 round-trips a Postgres cada signal cycle (1h). Fix: una sola query batch con `WHERE symbol = ANY(%s)` y agrupar en Python. Performance mejorada ~8x en esa función.

- ✅ **#2 ALTO — `except` sin loggear en `src/main.py:121`**: el cleanup del `collector_task` en shutdown atrapaba `Exception` y hacía `pass`. Era una bomba de tiempo similar al collector zombie. Fix: separar `asyncio.CancelledError` (esperado, pass silencioso) de `Exception` (loguear con `exc_info=True`).

- ✅ **#3 ALTO — Timeout RSS sin retry en `_fetch_rss` (`src/sensors/macro_calendar.py`)**: si ForexFactory estaba lento o caído, el bot perdía el alerta del día con un solo intento. Fix: 3 intentos con backoff exponencial (0s, 2s, 8s). Solo después del 3er fallo se eleva a `log.error` (visible en monitoreo).

- ✅ **#4 ALTO — Magic numbers en `tests/health/test_strength_formula.py`**: los tests hardcodeaban `percentile_long=15, percentile_short=97`. Si cambiaba el óptimo del sweep, los tests pasaban pero no validaban la nueva realidad. Fix: parametrizar con `@pytest.mark.parametrize` sobre 6 pares de percentiles (incluido P15/P75 del sweep estricto del 28/05). Los tests ahora validan propiedades matemáticas invariantes, no resultados específicos. De 6 tests → 26 tests parametrizados.

- ✅ **#5 MEDIO — Race condition en el UPDATE condicional de `tools/ops/manual_trade.py`**: el script podía duplicar el PnL del portfolio si el bot cerraba el trade exactamente entre el SELECT inicial y el UPDATE manual. Fix: UPDATE condicional con `WHERE id=%s AND exit_time IS NULL RETURNING id`. Si el bot ganó la carrera, `RETURNING` devuelve None y manual aborta limpio sin llamar a `record_trade_close`.

- ✅ **#6 MEDIO — State mutation sin lock en `src/sensors/*.py`**: los sensores mutan estado interno (`_current_state`, `_last_alert_at`, `_alerted`) sin locks. Hoy es seguro porque se llaman secuencialmente desde un único loop. Fix: agregar **invariante explícito documentado en código** (`src/sensors/__init__.py`) que advierte qué condiciones romperían el invariante (llamadas concurrentes, multi-task sharing, threads). Si en el futuro alguien viola eso, encuentra el aviso antes de causar race conditions silenciosos.

- ✅ **#7 MEDIO — Memory leak lento en el set `_alerted` de `src/sensors/macro_calendar.py`**: el housekeeping solo limpiaba entries cuyo evento volvía a aparecer en el RSS. Eventos pasados nunca vuelven → quedan ahí para siempre. Con 1 evento/día, ~365 entries muertos/año. Fix: parsear la fecha de la key y filtrar las del pasado (> 7 días).

**Validación final**: suite completa 131 → **151 tests OK** (los 20 extra son por el parametrize del #4).

**Lo que NO se arregló (por diseño, va a Fase 3 o largo plazo)**:
- Tests E2E del signal_loop (requiere infra de testing con DB de test).
- Tests del live mode del executor con ccxt mockeado.
- Tests de integración contra DB real.
- Bug latente en `src/ml/features.py:94` (`ts.dayofweek`): ML está deshabilitado.

### 27/05/2026 — Cobertura de tests críticos del risk management

Detectado durante una auditoría del código (27/05/2026) que el bot tenía 4 componentes críticos sin tests directos: `risk_checks.can_open_trade`, `executor.open_position`, `circuit_breaker` y `frozen_pairs`. Cualquier refactor podía romper el risk management sin que CI lo detecte.

Implementado:
- ✅ `tests/health/test_circuit_breaker.py` — 12 tests (trigger, expiration, persistencia DB, idempotencia, edge cases temporales).
- ✅ `tests/health/test_frozen_pairs.py` — 16 tests (threshold de 5 SL, racha rota por TP, las 3 condiciones de unfreeze, alerta única tras 48h, edge cases).
- ✅ `tests/health/test_executor_open_position.py` — 15 tests (validación de stake, cálculo de quantity SIN leverage como guardia, SL/TP simétricos LONG/SHORT, fees, metadata).
- ✅ `tests/health/test_can_open_trade.py` — 14 tests (cada uno de los 7 chequeos aislado + orden de prioridad + happy path).

**Total: 57 tests nuevos.** Suite final: 74 → 131 tests OK.

Estrategia: mockear `src.db` con `unittest.mock.AsyncMock`. Tests rápidos (<2 seg suite completa), deterministas, sin DB real, aislados.

Documentado en `docs/guia_alpha_bot.tex` sección "Tests automáticos del bot".

**Lo que NO incluye (deliberadamente)**: tests E2E del signal_loop, tests del live mode con ccxt mockeado, tests de integración con Binance real. Esas tareas mayores quedan en "Largo plazo" de este ROADMAP.

### 27/05/2026 — Fase 2: Logs estructurados (JSON opcional)

Completado el mismo día post-refactor de Fase 1.

- ✅ `src/utils/logging.py` refactorizado para soportar 2 formatos: "text" (default, retrocompatible) y "json" (estructurado, una línea JSON por log).
- ✅ Nuevo `JsonFormatter` con campos: `ts` (UTC ISO), `level`, `logger`, `message`, `exception` (si la hay), y todos los campos pasados via `extra={...}`.
- ✅ Filtrado de atributos internos de `LogRecord` para que no se filtren al JSON (pathname, funcName, lineno, etc.).
- ✅ Serialización segura de tipos no-JSON (datetime, etc.) como string.
- ✅ Idempotencia: `setup_logging` limpia handlers previos antes de agregar nuevos.
- ✅ `setup_logging(fmt=...)` toma el valor de `config/user.yaml > logging.format`.
- ✅ 9 tests nuevos en `tests/health/test_logging_format.py`. Total suite: 69 tests pasan.
- ✅ Por default sigue siendo "text" — el restart del bot no cambia comportamiento. Para activar JSON: cambiar `format: json` en config y restart.

**Pendiente para Fase 2.1 (opcional, cuando se haga Fase 3 + Loki):** agregar `extra={"component": ..., "symbol": ...}` en algunos logs clave del signal_loop, exit_loop y collector. Sin esto, los logs JSON ya son útiles pero los queries por dimensión necesitan parsear el `message`.

### 27/05/2026 — Refactor de deuda técnica de Fase 1

Completado el mismo día post-Fase 1, antes de empezar Fase 2.

- ✅ Extraído `tools/ops/_common.py` con utilidades compartidas: `format_age`, `color`, `check_mark`, `get_table_freshness`, `get_all_table_freshness`, `CRITICAL_TABLES`. Elimina la duplicación entre `healthcheck.py` y `status.py`.
- ✅ Partida la función monolítica `_print_status` (91 líneas) en sub-funciones: `_print_systemd_section`, `_print_data_freshness_section`, `_print_portfolio_section`, `_print_risk_section`, `_print_cycles_section`, `_print_alerts_section`. Ahora cada función hace una cosa.
- ✅ Agregado método público `send_message(text)` a `TelegramNotifier`. Reemplaza el uso de `_send` privado en `healthcheck.py`. Mejora encapsulación.

Aprobado explícitamente por el usuario antes de proceder (Mandamiento 8 cumplido). Tests siguen pasando (60/60). Deploy validado en VPS.

### 27/05/2026 — Fase 1: Observabilidad básica

Completado en sesión del 27/05/2026.

- ✅ **Punto 1**: healthcheck con freshness + cron horario + alertas Telegram → `tools/ops/healthcheck.py` + migración `c2d3e4f5a6b7_healthcheck_alerts`
- ✅ **Punto 2**: audit de `try/except Exception:` → 5 `except: pass` silenciosos convertidos en `log.warning/debug`
- ✅ **Punto 3**: tests E2E mínimos → `tests/health/test_collector_startup.py` con 4 tests que detectan bugs estilo collector zombie
- ✅ **Punto 4**: comando consolidado → `tools/ops/status.py`

Más detalles en CLAUDE.md sección "Caso de Estudio: El Collector Zombie" y "Fase 1: Observabilidad básica".

### 27/05/2026 — Fix collector zombie

- ✅ Restaurar `data_cfg = cfg["data"]` en `src/collector/main.py`
- ✅ Agregar `try/except` que loggee con `exc_info=True` en lugar de tragar errores silenciosamente

### 27/05/2026 — Refactor de leverage + bugs de PnL

- ✅ Eliminar concepto de leverage del código (Opción B del análisis crítico)
- ✅ Migración Alembic `a1b2c3d4e5f6` hace `trades.leverage` nullable
- ✅ Fixes asociados: compute_stake, drawdown diario, fees, get_open_trades

---

## Reglas para mantener este archivo

1. **Cuando termines algo del roadmap**, moverlo a "Hecho" con fecha. No borrar.
2. **Cuando descubras algo nuevo que arreglar**, agregarlo acá con prioridad y justificación.
3. **No agregar tareas vagas**. Si no podés escribir "Por qué" y "Cómo" en 2-3 oraciones, la tarea no está madura todavía — pensarla más antes de meterla.
4. **Revisar este archivo cada vez que abras una sesión nueva** de trabajo en el bot. Es la fuente de verdad sobre qué quedó pendiente entre sesiones.
