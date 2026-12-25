# Reset del experimento y arranque P15/P75 (28/05/2026)

> **Clase:** HISTÓRICO · **Fecha:** 28/05/2026 · **Movido acá:** 03/12/2026
> Texto original de `CLAUDE.md` > "Caso de Estudio", sin reescribir (solo los datos del VPS pasaron a `$VPS*`, ver `docs/private/INFRA.md`). Es anterior al formato de ocho campos de [README.md](README.md).

---

Después de 42 días corriendo el paper trading con P15/P97 en el VPS, se decidió tirar el experimento y arrancar de nuevo con la config del sweep estricto (P15/P75). Esta sección documenta el razonamiento y la ejecución.

## Por qué se reseteó

Tres números que se alinearon para forzar la decisión:

1. **PF=0.86** después de 105 trades cerrados. **Pérdida sostenida**, no break-even. Equity en $935 desde inicial $1000, drawdown 14.58% desde peak $1095. El PF estaba 35% por debajo del threshold mínimo de 1.30 para pasar a live.

2. **CERO SHORTs en 42 días**. La config P_short=97 era tan extrema que en todo el período no apareció una sola oportunidad de SHORT. Toda la pérdida vino de LONGs en mercado bajista (PPI +6% del 13/05, risk-off generalizado). El bot estaba **validando media estrategia**, no la estrategia completa de mean reversion bidireccional.

3. **El backtest contra el cual se comparaba era falso**. El sweep del 15/04 (PF=1.65 que justificó P15/P97) tenía look-ahead bias en los percentiles globales — calculaba P15/P97 sobre los 6 años enteros, incluyendo el futuro relativo a cada fold. El sweep estricto del 28/05 corrigió eso y dio óptimo nuevo P15/P75 con PF=1.48 (10% menor, lo esperable cuando se quita el sesgo). Comparar el paper (PF=0.86) contra un backtest sesgado (1.65) no decía nada útil.

**El argumento que pesó más**: el experimento actual no respondía la pregunta que importa para live ("¿este bot va a funcionar con plata real?"), porque el bot que iba a operar en vivo debería ser P15/P75 (el óptimo honesto), no P15/P97. Sumar más trades a la config vieja era invertir tiempo en un experimento que igual no iba a informar la decisión final.

## Argumento opuesto que se evaluó (y se descartó)

Si el paper actual remontaba y terminaba en PF > 1.3, sería información dura de que la estrategia funciona en vivo. Pero a 105 trades con PF=0.86 y trayectoria bajando, probabilísticamente eso era difícil. Y aun en el escenario favorable, lo que se confirmaría es que P15/P97 funciona, no la config que se va a operar después.

## Cómo se ejecutó

1. **Bot del VPS detenido con `systemctl stop`** (NO graceful — es paper trading, no había que esperar exits con plata real). Las 2 posiciones abiertas (TRX LONG y XRP LONG del 28/05 09:26 UTC) quedaron archivadas con `exit_time=NULL` — esa es la verdad histórica del momento del corte.

2. **Backup completo del VPS**: `backups/backup_pre_reset_20260528_1210.sql.gz` (37 MB). Posibilidad de rollback total si algo salía mal.

3. **Espejo del experimento en LOCAL como tablas `*_42d`**: el flow ideal era hacer un pull con `sync_db.py`, pero apareció un problema feo. Los IDs de `trades` en LOCAL (1-72) y VPS (1-180) se solapaban (ambos arrancaron en 1 desde el reset del 15/04, pero cada uno acumuló trades distintos). El pull insertó rows con esos IDs originales y mi primer intento de "actualizar exits faltantes" cruzó datos de trades distintos (el id=171 en LOCAL era TRX, en VPS era XRP — eran trades distintos con el mismo ID).

   Solución limpia: restaurar el dump del VPS en una DB temporal local (`alpha_bot_vps_mirror`), renombrar las tablas relevantes con sufijo `_42d`, dumpearlas desde esa DB temporal, importarlas en la DB principal LOCAL. Después TRUNCATE de las tablas live de LOCAL. Resultado: las `*_42d` en LOCAL son **espejo exacto del VPS al momento del shutdown**, no una mezcla rota.

4. **Reset del VPS via script versionado**: `migrations/data/2026_05_28_reset_vps_for_p15p75.py` (idempotente, con `--dry-run`, TRUNCATE de 7 tablas: trades/signals/signal_rankings/portfolio_snapshots/frozen_pairs/circuit_breaker_state/healthcheck_alerts). Mandamiento 5 cumplido.

5. **Actualización de `config/sweep_best.yaml`**: P_short 97 → 75, header con la nueva referencia al sweep estricto.

6. **Restart del bot**. Primera signal cycle generó 4 señales LONG (CRV strength 9.49, TRX 8.94, XRP 3.84, AAVE 1.58). Abrió CRV y TRX inmediatamente. Sensor A se disparó (`avg=18.9, neutral → low`) detectando mercado cargado a LONG.

7. **Detalle post-restart**: la tabla `benchmarks` no estaba en el script original de reset. Al refrescar Grafana se vio que la línea de Bot Equity arrancaba nueva el 28/05 pero las líneas de BTC/ETH hold arrastraban historia del 16/04. TRUNCATE adicional de `benchmarks` para que las 3 líneas arranquen juntas el 28/05. El bot la repuebla solo via `portfolio.take_snapshot()`.

## Lecciones para futuras sesiones

1. **No comparar paper contra un backtest sesgado**. Es trampa estadística. El sweep estricto es el único punto de comparación honesto, y solo aplica si la config en producción es la misma del sweep estricto.

2. **Si un experimento ya no responde la pregunta que importa, cortarlo**. Acumular trades en una config que no se va a operar en vivo es invertir tiempo en información sin aplicación.

3. **CERO SHORTs en 42 días es señal estructural, no aleatoria**. Cuando el bot operó solo LONGs durante 42 días no fue mala suerte — la config P_short=97 lo hacía estadísticamente improbable. Si en una sesión futura se observa otro caso de "la estrategia opera solo en una dirección", revisar si el threshold del lado opuesto está mal calibrado, no solo si "el mercado anda raro".

4. **Cuidado con IDs solapados al sincronizar DBs**. Cuando dos DBs arrancan sus secuencias desde 1 y acumulan rows distintos, los IDs no son únicos entre ellas. Hacer UPDATEs cruzados puede pisar datos sin warning. La solución segura es importar a una DB temporal y rebatutizar las tablas antes de mover al destino final.

5. **`benchmarks` también es estado del experimento**. Si en un futuro reset se vuelve a TRUNCATE-ar la DB del VPS, incluir `benchmarks` en la lista (no se incluyó esta vez por descuido — Grafana lo evidenció).
