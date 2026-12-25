# Las cinco auditorías del 28-29/05/2026

> **Clase:** HISTÓRICO · **Fecha:** 28-29/05/2026 (en orden cronológico: matemática, segunda, tercera, cuarta, quinta) · **Movido acá:** 03/12/2026
> Texto original de `CLAUDE.md` > "Caso de Estudio", sin reescribir (solo los datos del VPS pasaron a `$VPS*`, ver `docs/private/INFRA.md`). Es anterior al formato de ocho campos de [README.md](README.md).

---

## Caso de Estudio: Auditoría matemática del 28/05/2026 (7 hallazgos arreglados)

Tras el reset del experimento (sección siguiente), antes de dejar correr el bot, hice una auditoría profunda del código matemático del backtest, el sweep y las funciones de signals. Encontré 7 hallazgos y arreglé 6 el mismo día. Detalle completo en `ROADMAP.md` sección "28/05/2026 (segunda parte)".

**Resumen para futuras sesiones**:

| # | Componente | Severidad | Fix |
|---|---|---|---|
| 1 | Fees del backtest mal documentados (taker 0.04% en código vs 0.05% real Binance) | HIGH | Corregido en `engine.py` y `config/infra.yaml` |
| 2 | Sharpe ratio matemáticamente incorrecto | HIGH | Reescrito con returns diarios + sqrt(252) |
| 3 | `searchsorted side='left'` subestima percentil con valores iguales | MEDIUM | **NO arreglado** — documentado para revisión futura |
| 4 | Strength LONG vs SHORT en escalas distintas (0..15 vs 0..25) | MEDIUM | Nuevo campo `strength_pct` (0..1) + bot usa eso para priorizar |
| 5 | Score arbitrario + bug `pf=0` cuando `gross_loss=0` | MEDIUM | PF cap a 10 + 3 rankings paralelos |
| 6 | Benchmarks silenciosamente mentían al no haber candles | MEDIUM | Error explícito |
| 7 | `rolling_cumulative` asumía espaciado regular sin chequear | LOW | Warning en logs con timestamps opcionales |

**El más serio fue el #1** (fees): el bot histórico cobraba 25% menos fees de los reales. Eso significa que el PF=1.48 del sweep estricto del 28/05 mañana está ligeramente inflado. El sweep nuevo (con fees corregidos) va a dar un número más conservador. Pendiente correrlo.

**El que tiene impacto operativo más visible es el #4** (strength_pct). Antes del fix, en una situación con LONG strength=10 y SHORT strength=12, el bot abría el SHORT — pero el LONG estaba al 67% de su máximo y el SHORT al 48%. Después del fix, el bot prioriza por % del máximo y el LONG se abre primero.

**Lecciones para futuras sesiones**:
1. **Comentarios que mienten son peor que no comentar**. El comentario "0.08% round trip" llevaba meses junto al código que en realidad calculaba 0.10%. Si vas a comentar un cálculo, dejá un test que verifique que el comentario sigue siendo cierto.
2. **Pequeños sesgos asimétricos se acumulan**. Cada uno de los 7 hallazgos por separado parecía menor. Juntos podían distorsionar significativamente el ranking de configs del sweep.
3. **Cuando hay asimetría conocida (LONG/SHORT con diferentes max), normalizar antes de comparar**. Mantener la asimetría en el dato base (strength absoluto) es OK porque es lo que el código calcula. Pero para decisiones de ranking, comparar % del máximo.
4. **Antes de dar por validado el "óptimo" del sweep, mirar 3 rankings, no 1**. Si las top configs son distintas en PF, consistency y score, el "ganador" del score es probablemente overfit.


## Caso de Estudio: Segunda auditoría del 29/05/2026 (5 hallazgos adicionales)

Después de la primera auditoría matemática y el bot quedar limpio operando, el usuario pidió ampliar el alcance. Revisé `executor.py`, `exit_loop.py`, `risk_checks.py` (no estaban en el primer audit). Encontré 5 más:

| # | Componente | Severidad | Fix |
|---|---|---|---|
| 8 | Backtest cobraba maker en entry, live usa taker siempre | MEDIUM | `engine.py` entry usa taker → round trip 0.14% |
| 9 | `live_prices` solo se actualizaba con trade abierto | HIGH | signal_cycle refresca live_prices para los 8 pares |
| 10 | Trades `end_of_data` distorsionaban PF del backtest | MEDIUM | `compute_metrics` los filtra explícitamente |
| 11/12 | Falsas alarmas (race condition que sí estaba cubierta) | — | No aplica |
| 13 | Fallback peligroso en `get_open_trades` sin warning | MEDIUM | Warning explícito |
| 14 | `get_current_price` caía a candle vieja sin avisar | LOW | Warning con timestamp |

**Impacto neto**: el PF del sweep estricto ahora baja más por el #8 (~3% adicional de fees). Estimación final del sweep nuevo: **~1.38-1.42**.

Bot reiniciado en VPS el 29/05/2026 06:21 UTC. Tests 151/151 OK.


## Caso de Estudio: Tercera auditoría del 29/05/2026 (4 fixes adicionales + 3 documentados)

El usuario pidió cobertura completa: "no me quiero comer 42 días de nuevo en donde me entero que todo esta mal". Audit a TODOS los archivos no revisados: risk components, daily_summary, signal_loop, sensors, collector.

| # | Componente | Severidad | Fix |
|---|---|---|---|
| 15 | `daily_summary.py` PF sin descontar fees | HIGH | Usa `pnl_usd - fees_usd` |
| 16 | `daily_summary.py` "wins" antes de fees | MEDIUM | Filtra por neto |
| 17 | `frozen_pairs.check_and_freeze` (falsa alarma) | — | OK |
| 18 | `btc_regime` usaba `MAX(close)` daily | MEDIUM | `DISTINCT ON (DATE) ORDER BY ts DESC` |
| 19 | `macro_calendar` hardcodeaba UTC-4 sin DST | MEDIUM | `ZoneInfo("America/New_York")` |
| 20-22 | LOW (acoplamiento, estado global, microbug CB) | LOW | Documentados, no urgentes |

**Total proyecto al 29/05/2026 06:36 UTC: 19 hallazgos detectados, 14 arreglados, 3 documentados como LOW, 2 falsas alarmas**.

Bot reiniciado: 06:36 UTC. Tests 151/151 OK.


## Caso de Estudio: Cuarta auditoría del 29/05/2026 (calidad código + memoria VPS)

El autor preguntó si el código está prolijo y si el bot es respetuoso con la memoria del VPS. Audit empírico:

**Calidad del código**: por encima del promedio de bots personales. Ningún archivo monstruoso (max 744 líneas en sweep.py). Estructura por intención clara. Naming honesto. Raíz limpia. NO es choclo.

**Memoria**:
- VPS DigitalOcean tiene 961 MB. Bot consumía 414 MB (42%) antes del fix. Sin swap. *(Nota 09/09/2026: el VPS ya tiene 2 GB de swap. Esta línea describe el estado de mayo y se deja como registro.)*
- Hallazgo: `src/signals/funding_rate/__init__.py` re-exportaba funciones de `backtest.py`. Eso cargaba pandas al iniciar el bot vivo. Pandas no se usa en producción (solo backtest/sweep/monte_carlo/ML, todos local).
- Fix: lazy import vía `__getattr__`.
- **Cuidado con la medición**: justo después del restart el RSS bajó a 276 MB (-138 MB), pero después del primer signal cycle estabilizó en 388 MB (-26 MB respecto al baseline 414). El número real sostenido es **26 MB de ahorro**, no 138. La diferencia: el bot tarda algunos minutos en cargar todo lo que efectivamente usa en runtime (ccxt markets, primer batch de funding rates, etc).

**Lección operativa para futuras mediciones de RAM**: nunca creer el primer número post-restart. Esperar 5-10 minutos.

**Recomendación**: si el autor pasa a live, considerar upgrade a droplet 2 GB (~$6/mes) para margen.

Documentado en detalle en `docs/guia_alpha_bot.tex` sección `sec:calidad-codigo-memoria`.


## Caso de Estudio: Quinta auditoría del 29/05/2026 (seguridad)

Cubrí: secretos, configuración del VPS, exposición a internet, SQL injection, dependencias con CVE.

| Severidad | Hallazgo | Fix |
|---|---|---|
| 🔴 HIGH | `.env` del VPS con permisos 644 (legible por cualquier usuario del sistema) | `chmod 600` |
| 🔴 HIGH | `$VPS_USER` tenía `NOPASSWD: ALL` en sudoers | Borrado `/etc/sudoers.d/$VPS_USER`, reemplazado por allowlist específica solo para comandos del bot |
| 🟡 MEDIUM | `requirements.txt` con `>=`, sin pin exacto | Pin exacto con `==`, regenerado |
| 🟡 MEDIUM | Dependencias desactualizadas (cryptography 46→48, etc) | Actualizadas en LOCAL y VPS |
| 🟡 MEDIUM | fail2ban | **Descartado**: SSH solo por clave hace que la fuerza bruta no entre. fail2ban solo bajaría ruido en logs |
| 🟡 MEDIUM | Puerto SSH no estándar | **Descartado**: riesgo de quedar afuera del VPS supera beneficio |
| 🟢 LOW | f-string SQL en `_common.py` | Validador con allowlist explícito |

**Importante operativo**: con sudo limitado, para administrar el VPS (apt, modificar `/etc/`) el autor necesita usar la consola web de DigitalOcean o agregar su clave SSH a `/root/.ssh/authorized_keys`. La operación rutinaria del bot (start/stop/restart/status/journalctl) sigue funcionando sin password.

**Pendiente para antes de live**: actualizar ccxt (4.5.47 → 4.5.56) con testing, ejecutar `pip-audit` periódicamente para CVEs.

**Bot reiniciado**: 17:34 UTC con dependencias actualizadas. 151/151 tests OK.
