# Mandamientos de Arquitectura — Alpha Bot

> **Para:** IA y quien mantiene · **Clase:** REGLA (cambia solo por decisión explícita del autor) · **Revisado:** 03/12/2026
> **Responde:** ¿qué reglas propias de este proyecto no se rompen?
> Hasta el 03/12/2026 este archivo se llamaba `ARCHITECTURE.md` y estaba en la raíz: las referencias
> del código a "ARCHITECTURE.md E1/E3" o "Mandamiento N" apuntan acá. La arquitectura de verdad
> (cómo está armado) está en [`ARCHITECTURE.md`](ARCHITECTURE.md), en esta misma carpeta.

> Este archivo es de lectura obligatoria antes de tocar el repo.
> Está dirigido a cualquier IA, asistente o herramienta automática que escriba código en este proyecto.
> También sirve de referencia cuando quieras corregir un cambio que no respeta estas reglas.

## Contexto del problema

La IA es rápida. Puede leer 6.000 líneas en segundos, generar 500 líneas de código de un saque,
unificar tres funciones en una sin parpadear. Esa velocidad es engañosa: el código generado rápido
**suele compactar lo que no debería compactarse, duplicar lo que debería ser único, y mezclar
responsabilidades que un humano separaría sin pensar**.

El humano que abra este repo no tiene la velocidad de la IA. Necesita poder navegar el proyecto,
entender de dónde sale cada cosa, y modificar una pieza sin temer que rompa otra. Si el repo está
optimizado solo para la velocidad de la IA, queda inservible para un humano y, peor, queda inservible
para la propia IA en una sesión futura sin contexto.

**Estos mandamientos existen para frenar a la IA cuando su velocidad la lleva a tomar atajos
que cuestan caro a largo plazo.**

---

## Los mandamientos

### 1. Una cosa, un lugar

Cada concepto tiene exactamente una fuente de verdad.

- La whitelist de pares vive en `config/pairs.yaml`. **No** se replica en scripts ni en código.
- Los parámetros del sweep viven en `config/sweep_best.yaml`. **No** se hardcodean en `run_sweep.py`.
- Las constantes del exchange (fees, leverage máx) viven en `config/infra.yaml`. **No** se duplican en módulos.

Si encontrás la misma constante en dos archivos, **uno está mal**. Borrá el duplicado y hacé que ambos consuman la fuente única.

### 2. La raíz del repo es sagrada

La raíz solo tiene archivos que un humano espera ver al primer vistazo:
`README.md`, `README.es.md`, `CLAUDE.md`, `docs/`, `config/`, `src/`, `tools/`, `scripts/`, `sql/`, `migrations/`, `grafana/`, `requirements.txt`, `.env.example`, `docker-compose.yml`.

**Ningún script ejecutable suelto en la raíz.** Los scripts viven en `tools/` agrupados por intención de uso (`tools/analysis/`, `tools/periodic/`, `tools/ops/`).

Antes de crear un archivo en la raíz, preguntate: *¿esto es de los 10 archivos más importantes del proyecto?*. Si la respuesta es no, va en una subcarpeta.

### 3. Un archivo, una responsabilidad

Si un archivo pasa de **300 líneas**, leelo entero antes de tocarlo. Si lo que ves son 4 cosas
distintas conviviendo (loop de señales + loop de exits + resumen diario + shutdown), **partilo**.

La regla negativa: **no metas funciones nuevas en el archivo más grande "porque está ahí".**
Si una función no comparte responsabilidad con las que ya viven en ese archivo, va en otro.

### 4. Las funciones puras viven separadas de la I/O

Calcular un percentil, computar una strength, decidir si un cumulative cruzó un threshold:
**funciones puras**. Reciben datos en memoria, devuelven datos en memoria. **No tocan DB,
no tocan red, no tocan logs.**

Las funciones puras viven en archivos `*/core.py`. Los adapters que leen de DB o de red
viven en archivos separados (`*/live.py`, `*/backtest.py`) y **llaman** al core.

Esta separación elimina la duplicación de "una función para live y una idéntica para backtest".

### 5. Lo que se ejecuta en producción se versiona

Si vas a tocar la base de datos del VPS:
- El cambio se escribe primero como script en `migrations/data/YYYY_MM_DD_descripcion.py`.
- El script se commitea **antes** de ejecutarlo.
- El script es **idempotente** (correrlo dos veces no rompe nada).
- El script imprime conteos antes/después y hace backup si borra.

**No corrás SQL a mano en producción si el equivalente no está en un archivo del repo.**
Lo que no está versionado, no existió.

### 6. Los cambios de schema usan migraciones

Cualquier `ALTER TABLE`, `CREATE TABLE`, `DROP COLUMN` se escribe como migración Alembic en
`migrations/versions/`. **No** hay SQL suelto aplicado a mano. **No** hay un schema "vivo"
distinto al que reconstruye `alembic upgrade head`.

Si hoy en la DB hay algo que no se reconstruye desde las migraciones, **ese algo está mal**.

### 7. Los nombres no mienten

- `run_backtest.py` y `run_backtest_full.py` no pueden coexistir sin que sus nombres expliquen
  por qué son distintos. Si uno deprecó al otro, **borrá el viejo**.
- `extended`, `full`, `v2`, `new`, `_old`: red flags. Si el nombre no dice qué hace, no lo dice
  porque no se pensó.
- Una función llamada `compute_signals()` calcula señales. **No** abre conexiones a DB,
  **no** escribe logs de Telegram, **no** registra métricas. Si lo hace, su nombre miente.

### 8. La IA no decide arquitectura sola

Cuando una IA propone "voy a unificar estos tres archivos en uno" o "voy a crear esta clase nueva
para abstraer X": **frenar y preguntar.** Esa decisión cambia cómo se navega el proyecto.
Una IA puede leer la abstracción nueva en 2 segundos. Un humano necesita días para internalizarla.

La IA puede:
- Mover archivos siguiendo una instrucción explícita.
- Extraer una función pura cuando hay duplicación demostrable.
- Renombrar siguiendo una convención ya establecida.

La IA NO puede (sin aprobación):
- Crear capas de abstracción nuevas (clases base, interfaces, protocolos).
- Inventar patrones (factory, registry, dependency injection) si el repo no los usaba.
- Consolidar módulos "porque son parecidos" sin que el humano confirme que comparten responsabilidad.

### 9. Comentarios cuando explican el porqué, no el qué

```python
# Mal: explica el qué (que ya se ve en el código)
# Iterate over symbols and compute the cumulative funding
for symbol in symbols:
    ...

# Bien: explica el por qué (que NO se ve en el código)
# Iteramos por símbolo en vez de batch SQL porque la API de Binance limita 1000 readings
# por request y necesitamos hasta 6 años de historia (~6500 readings).
for symbol in symbols:
    ...
```

Si el comentario describe lo que el código hace, **borralo.** Si describe por qué se eligió ese
camino y no otro, **dejalo.**

### 10. La IA puede leer rápido, el humano necesita ESTRUCTURA

Decisiones de diseño que prioricen al humano sobre la IA:

- **Carpetas explícitas por intención** (`tools/analysis/`, `tools/periodic/`) en vez de
  todo plano "porque la IA encuentra igual".
- **Archivos chicos y nombres claros** en vez de archivos grandes con secciones lógicas
  separadas por comentarios "porque la IA navega bien con scroll".
- **Repetición controlada** cuando la abstracción mata la legibilidad. Tres líneas similares son
  más legibles que un decorador clever que hace lo mismo.
- **Configuración separada del código**, no constantes top-level "porque la IA puede grep".

La pregunta de control: *si un dev humano abre este archivo sin contexto, ¿entiende qué hace
en 30 segundos?*. Si la respuesta es no, hay trabajo de orden por hacer.

### 11. Antes de borrar, archivar

Si una funcionalidad/script/tabla deja de usarse, **no se borra silenciosamente.** Se mueve a
`legacy/` (en código) o se renombra con sufijo `_legacy` (en DB). El humano que vuelve a leer
el repo después de 3 meses tiene que poder reconstruir la historia: *"esto estuvo, se cambió por X
en tal fecha, por estas razones"*.

CLAUDE.md sirve para esto. Las tablas `_legacy` en la DB local sirven para esto.

### 12. CLAUDE.md y este archivo son contratos

Cualquier IA que toque este repo lee primero `CLAUDE.md` (qué leer y qué no romper) y
`docs/RULES.md` (este archivo, reglas de cómo escribir).

Si la IA propone algo que viola estas reglas, **el humano tiene autoridad para rechazar el cambio
con solo decir "viola el mandamiento N°X"**. La IA no puede argumentar que la regla es
"innecesaria" o "se puede flexibilizar". Las reglas existen porque ya pagamos el costo de no
tenerlas.

### 13. Toda herramienta que simule algo se ata a lo validado con un test

**Esta es la regla más cara del proyecto: se pagó seis veces antes de escribirla.**

Seis veces una herramienta midió algo distinto de lo que decía medir, y **ninguna fue un bug
escrito**. Las seis fueron una suposición que nadie verificó:

| # | Qué asumía la herramienta | Qué hacía el sistema real |
|---|---|---|
| 1 | el backtest desactivaba el SL durante el `min_hold` | el bot vivo lo ejecuta siempre |
| 2 | el collector guardaba el funding "del período" | guardaba la **predicción**, no la tasa liquidada |
| 3 | el Monte Carlo sampleaba de un pool con SHORTs | la estrategia era long-only |
| 4 | el carry operaba el universo validado (36 pares) | operaba la whitelist heredada (8 pares) |
| 5 | el test medía el efecto de apalancar | el vol targeting lo cancelaba |
| 6 | la MA de 200 eran 200 días | eran 280 de calendario al mezclar mercados |

Los tests del proyecto no detectaron **ninguno**. Todos se encontraron a mano, mirando un
resultado que olía raro. La conclusión no es "tener más cuidado" —eso se intentó cuatro veces y
falló la quinta y la sexta— sino que hacía falta un mecanismo:

> Si escribís una herramienta que simula, backtestea, replica o reimplementa algo que ya existe
> validado, **el mismo commit trae un test que corre las dos y exige resultados idénticos.**

Ejemplos vivos en el repo:
- `tools/analysis/trend_replay.py` — corre el core REAL del bot día por día sobre 6 años contra el
  backtest que lo validó: 2378/2378 señales idénticas.
- `tests/test_simlab_paridad.py` — ata las cuatro copias del motor de simulación a la fuente única.

**Corolario**: un resultado con forma de meseta perfecta o de coincidencia demasiado limpia merece
que se revise si el experimento se está midiendo a sí mismo. Así se detectó el #5.

---

## Cuando una regla esté en duda

1. Releer este archivo.
2. Si la duda persiste, agregar una pregunta al final de este archivo bajo "Dudas pendientes".
3. **No resolver la duda inventando una nueva regla en el momento.** Eso vuelve a generar el caos
   que estos mandamientos buscan evitar.

---

## Excepciones vigentes (leer antes de "arreglar" algo que parece violar una regla)

Estas son desviaciones **deliberadas y aprobadas**. Están acá justamente para que una sesión
futura no las "corrija" y rompa algo. Si vas a tocar una de estas, preguntá primero.

### E1. Los parámetros de `src/trend/` viven en el código, no en `config/`

**Parece violar el Mandamiento 1** (configuración separada del código, una fuente de verdad en
`config/`). Es a propósito.

`MA_WINDOW` y `VOL_TARGET` viven en `src/trend/core.py` porque hay un test vivo que los valida:
`tools/analysis/trend_replay.py` corre ese core día por día sobre 6 años y verifica que reproduce
el backtest que aprobó la estrategia (2.351/2.351 señales idénticas al 07/08/2026). Si los
parámetros estuvieran en un YAML, cualquiera los cambiaría sin re-correr el replay y el bot pasaría
a operar **otra estrategia** sin que nadie se entere.

Eso no es hipotético: es exactamente lo que pasó con el carry, que corrió 54 días con un universo
de 8 pares cuando fue validado con 36, y el error solo apareció al ver el resultado en cero.

**Regla asociada: si tocás un parámetro de `src/trend/core.py`, re-corré el replay.** Si el replay
no da paridad, el bot dejó de ser la estrategia validada y la documentación quedó mintiendo.

**Y antes de correrlo, backfilleá** (`python -m src.collector.main --backfill`). El replay lee la
DB **local**, que solo se actualiza cuando alguien corre el collector a mano; el bot vive en el VPS
con su propia DB al día. El 02/09/2026 se encontró al replay dando "PARIDAD OK" sobre datos
congelados 26 días antes: no cubría ninguno de los días que el bot llevaba operando, y su bloque
"ESTADO HOY" afirmaba que el bot debía estar afuera del mercado mientras llevaba dos semanas
comprado. Desde entonces avisa cuando los datos están viejos y acota el veredicto a la fecha que
cubre, pero **el aviso no reemplaza al backfill**: un verificador que no verifica el período que
importa da falsa calma, y la falsa calma no se nota como se nota un error.

La fuente única sigue siendo una sola (`core.py`): los scripts de `patio_de_recreo/` que verifican
la config elegida la **importan** de ahí, no la repiten.

### E3. Lo pre-registrado del trader DeepSeek vive en `src/llm_trader/core.py`

Misma desviación que E1, por el mismo motivo. Los siete activos, el horario de decisión, el
modelo, los límites por decisión y las reglas de ejecución están en `core.py` y no en `config/`
porque son lo que se firmó en `reports/experimentos/04_trader_deepseek.md`. Cambiar uno es correr
otro experimento: tiene que quedar en un commit con su motivo, no en un YAML.

Lo que sí está en `config/` es lo operativo que no cambia el experimento: el tope de gasto
mensual (`user.yaml > llm_trader`) y los precios de la API (`infra.yaml > deepseek`). La clave va
en el `.env` y se relee en cada vuelta del loop, para que cargarla no requiera reiniciar.

**Regla asociada**: las carteras 1 y 2 comparten consigna (`consigna.py`). Si se cambia
la de una, se cambian las dos y el contador del experimento vuelve a cero; si no, la comparación
deja de medir las noticias y pasa a medir la redacción.

**La cartera 5 (EXP-05, desde 11/11/2026)** es la 1 con permiso para vender en corto
(`core.CON_CORTOS`). Recibe la consigna de la 1 más la regla de los cortos, y se sumó sin cambiar
una coma de lo que reciben la 1 y la 2: `tests/test_llm_cortos.py` guarda una huella de esos
textos. **Si ese test falla, no se actualiza la huella**: se revierte el cambio, o se decide a
conciencia que EXP-04 arranca de nuevo.

**La cartera 6 (EXP-06, desde 16/11/2026)** es la 5 con apalancamiento hasta 3x
(`core.CON_APALANCAMIENTO`). Sus tres parámetros (`APALANCAMIENTO_MAXIMO`, `MARGEN_MANTENIMIENTO`,
`TASA_PRESTAMO_ANUAL`) también viven en `core.py`, por lo mismo. `tests/test_llm_apalancado.py`
guarda la huella de lo que recibe la 5 (y repite la de la 1 y la 2). Dos piezas nuevas:

- **`llm_intereses`**: el interés de la plata prestada es contabilidad, así que va a la base y el
  efectivo de la 6 se reconstruye con `llm_trades` menos esa tabla (la misma lección del carry).
- **`vigia.py`**: una tarea aparte en el mismo proceso que escucha precios en vivo (WebSocket de
  Binance, Yahoo cada minuto) y liquida si hace falta. Comparte la cartera con las órdenes del día,
  así que cada cartera tiene un `candado` (`asyncio.Lock`) y la liquidación vuelve a mirar el
  margen adentro. El loop de 15 minutos repite el chequeo como red de seguridad. **No llama a
  DeepSeek.**

### E2. `patio_de_recreo/` está en la raíz

**Viola el Mandamiento 2** (la raíz solo tiene los archivos que un humano espera al primer vistazo).
Está por pedido explícito del autor (07/08/2026) como espacio de exploración libre: 84 corridas de
9 mecánicas distintas, sin restricción de método ni de mercado, de donde salió la estrategia que
hoy corre en producción.

Es una carpeta **desechable**: se puede borrar entera sin romper nada del bot. Lo que sobrevivió a
la exploración ya está en `src/trend/` y documentado en `patio_de_recreo/HALLAZGO.md`.

## Dudas pendientes

(Ninguna por ahora.)
