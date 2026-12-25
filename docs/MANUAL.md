# Manual de operación — Alpha Bot

> **Para:** quien opera (el autor) e IA · **Clase:** VIVO · **Revisado:** 03/12/2026
> **Responde:** ¿cómo se levanta, se opera, se despliega, se recupera, y qué hago si algo falla?
>
> **Datos del VPS**: en los comandos, `$VPS` es `usuario@host` (el valor de `VPS_SSH_HOST` del
> `.env`), `$VPS_DIR` la carpeta del repo allá, `$VPS_USER` y `$VPS_HOME` el usuario y su carpeta.
> Los valores reales están en `docs/private/INFRA.md` (no se versiona). En PowerShell:
> `$VPS = "<lo de VPS_SSH_HOST>"` antes de copiar un comando.

Bot de trading automatizado sobre Binance. Empezó explotando la reversión a la media del funding
rate en perpetuos; hoy corre el trader DeepSeek (EXP-04/05/06) en paper. **No opera con dinero
real.** Qué corre hoy y con qué números: [`ROADMAP.md`](ROADMAP.md) > Estado.

| Qué buscás | Dónde |
|---|---|
| Cómo está armado (diagramas, componentes, tablas) | [ARCHITECTURE.md](ARCHITECTURE.md) |
| Las reglas para modificar el repo (los 13 mandamientos) | [RULES.md](RULES.md) |
| Qué corre hoy, qué hay pendiente y qué se hizo | [ROADMAP.md](ROADMAP.md) |
| Qué tiene que cumplir el bot para considerarse sano | [slos.md](slos.md) |
| Por qué se decidió algo | [decisions/](decisions/) |
| Qué se rompió y qué lo previene | [postmortems/](postmortems/) |
| El proyecto contado para alguien de afuera | [README](../README.md) · [español](../README.es.md) |

---

## Tabla de contenidos

- [1. Levantar todo sin ayuda (PC)](#1-levantar-todo-sin-ayuda-pc)
- [2. Levantar el entorno desde cero](#2-levantar-el-entorno-desde-cero)
- [3. Correr el bot en paper local](#3-correr-el-bot-en-paper-local)
- [4. Operación cotidiana (Grafana + Telegram)](#4-operación-cotidiana-grafana--telegram)
- [5. Tareas periódicas (sweep, discovery, sync)](#5-tareas-periódicas-sweep-discovery-sync)
- [6. Desplegar al VPS](#6-desplegar-al-vps)
- [6.5. Bootstrap del VPS (primera vez o reconstrucción)](#65-bootstrap-del-vps-primera-vez-o-reconstrucción)
- [7. Detener el bot sin perder trades](#7-detener-el-bot-sin-perder-trades)
- [8. Recovery y backups](#8-recovery-y-backups)
- [9. Pasar de paper a live (cuando llegue el momento)](#9-pasar-de-paper-a-live-cuando-llegue-el-momento)
- [10. Troubleshooting común](#10-troubleshooting-común)
- [11. Performance esperada](#11-performance-esperada-referencia-para-vigilar)
- [13. Glosario](#13-glosario)

El diagrama de flujo (antes §0), el layout (§1) y el modelo de datos (§12) están en
[ARCHITECTURE.md](ARCHITECTURE.md).

---

## 1. Levantar todo sin ayuda (PC)

Todos los comandos de este archivo se probaron en la máquina real el 05/11/2026. Un test
(`tests/health/test_manual_levantar.py`) verifica que los scripts, módulos y servicios que
se nombran acá sigan existiendo: si renombrás uno, el commit no pasa hasta actualizar esto.

### Lo primero: qué corre dónde

Es lo que más ordena. **El bot no depende de tu PC.** Podés apagarla y sigue decidiendo.

| Pieza | Dónde corre | ¿Se levanta solo? |
|---|---|---|
| El bot (trader DeepSeek) | VPS | Sí. Si se cae, systemd lo levanta en 30 s |
| Túnel al VPS | Tu PC | Sí, al prender la PC (carpeta de Inicio de Windows) |
| Postgres local | Tu PC | Sí, es un servicio de Windows |
| Docker Desktop | Tu PC | **No**: hoy no arranca con Windows |
| Grafana | Tu PC, en Docker | Sí, en cuanto Docker esté abierto |
| Chat y maqueta | Tu PC | **No**: hay que abrirlo |

### La forma corta

| Querés | Doble clic en |
|---|---|
| Levantar todo y que se abra todo | `scripts\levantar_todo.bat` |
| Ver qué está andando, sin tocar nada | `scripts\estado_todo.bat` |
| Solo el tablero | `scripts\ver_tablero.bat` |
| Solo el chat y la maqueta | `scripts\abrir_reino.bat` |

Se pueden correr las veces que quieras: si algo ya está arriba, no lo duplican. Si algo no
levanta, lo dicen y te muestran qué hacer. `levantar_todo` abre Docker Desktop si está cerrado.

### A mano, con la terminal

Abrí PowerShell y parate en el proyecto. Todo lo de abajo arranca desde acá:

```powershell
cd D:\Proyectos_Codigo\TradingBots\alpha_bot
```

#### El bot

No se levanta desde la PC: se le habla por SSH. Primero cargá la dirección del VPS, que vive
en el `.env`. Vale para toda esa ventana de PowerShell:

```powershell
$vps = (Select-String '^VPS_SSH_HOST=' .env).Line -replace '^VPS_SSH_HOST=',''
```

Mirar, sin tocar nada:

```powershell
ssh $vps "systemctl is-active alpha-bot"                                  # ¿está vivo?
ssh $vps "cd alpha_bot && .venv/bin/python -m tools.ops.status"           # estado completo
ssh $vps "cd alpha_bot && .venv/bin/python -m tools.ops.healthcheck --report"  # chequeos
ssh $vps "cd alpha_bot && .venv/bin/python -m tools.ops.deepseek"         # clave y saldo
ssh $vps "sudo journalctl -u alpha-bot -n 50 --no-pager"                  # últimos logs
```

Actuar:

```powershell
ssh $vps "sudo systemctl start alpha-bot"     # si está parado
ssh $vps "sudo systemctl restart alpha-bot"   # reiniciarlo
ssh $vps "sudo systemctl stop alpha-bot"      # pararlo
```

Ojo: **el bot decide a las 16:30 de Nueva York.** Si lo tenés parado a esa hora, ese día
no se pierde del todo porque reintenta en la vuelta siguiente, pero el experimento se mide
por días: no lo dejes parado de más. Reiniciarlo no pierde nada, porque la contabilidad se
reconstruye de la base. El archivo `STOP` de la estrategia de funding no hace falta con
este bot: para cortarlo alcanza con `systemctl stop`.

#### El túnel

Conecta la base del VPS con tu PC, en el puerto 5433. Sin él, Grafana abre pero no muestra
datos.

```powershell
powershell -ExecutionPolicy Bypass -File scripts\vps_tunnel.ps1
```

Dejá esa ventana abierta: si se cierra, se cae el túnel. Se reconecta solo si se corta.

#### Grafana

Hace falta tener Docker Desktop abierto.

```powershell
docker compose up -d grafana-llm      # lo que corre hoy
docker compose ps                     # qué quedó andando
docker compose logs grafana-llm --tail 30   # si algo anda mal
```

Abrí <http://localhost:3010/d/llm-main>. Usuario `admin`; la clave es
`GRAFANA_ADMIN_PASSWORD` del `.env`.

El tablero se navega por pestañas (Resumen, 1 · Internet, 2 · Solo precio, 5 · Cortos,
6 · Apalancada, 3 y 4 · Controles, ¿Acierta?, Movimientos, Salud). Cada una tiene su dirección, para
guardarla en favoritos: <http://localhost:3010/d/llm-main?dtab=salud>, `?dtab=acierta`,
`?dtab=5-cortos`... Si se edita el tablero (`grafana/llm/dashboards/llm.json`), Grafana no
lo relee solo: `docker compose restart grafana-llm`. Cómo está armado: `grafana/llm/README.md`.

Arriba del tablero está el link **Precios de cualquier activo**
(<http://localhost:3010/d/precios>): elegís el **Tipo** (cripto, acciones, Buenos Aires,
monedas...) y después el **Activo** por su nombre, y muestra el precio y el gráfico de
velas del rango que elijas. Si no está en la lista, tipo **Otro** y escribís el símbolo
de Yahoo. Con la **Vela** en *Automática* se ajusta sola al rango; si elegís una que Yahoo
no da para ese rango, usa la automática y lo dice el título del gráfico. Le pide los datos
a Yahoo desde la PC: no toca el bot, ni el VPS, ni la base. Si dice "404", el símbolo
escrito en *Otro* no existe en Yahoo.

| Puerto | Qué es | Comando |
|---|---|---|
| 3010 | Lo que corre hoy | `docker compose up -d grafana-llm` |
| 3013 | Trend, archivado | `docker compose up -d grafana-trend` |
| 3012 | Carry, archivado | `docker compose up -d grafana-carry` |
| 3011 | Futuros, archivado | `docker compose up -d grafana-legacy` |
| 5050 | pgAdmin | `docker compose up -d pgadmin` |

Estos puertos se abren solo desde esta PC (Docker los publica en `127.0.0.1`): desde
otra compu o el celular de la casa no se ven, a propósito.

El puerto 3000 **no** es Grafana: hoy lo usa `open-webui`, que no es de este proyecto.

#### El chat y la maqueta

```powershell
.venv\Scripts\python.exe -m tools.reino.servidor
```

Dejá esa ventana abierta y entrá a <http://127.0.0.1:8377/> en Chrome. Si abrís el HTML del
Escritorio directamente, la maqueta anda pero el chat no: la clave de DeepSeek la guarda este
servidor, y por seguridad no atiende a una página abierta como archivo.

Lee el proyecto una vez, al arrancar. **Si cambiaste documentos, reinicialo** para que el
chat los vea. Tiene tope de US$ 1 por mes y se apaga solo si el saldo de DeepSeek baja de
US$ 5, porque la cuenta es la misma que paga el experimento. Esos valores están en
`tools/reino/servidor.py`.

#### La web

No tiene nada que ver con el bot: es la página que cuenta el proyecto.

```powershell
cd web
npm run dev
```

Quiere usar el puerto 3000, pero como está ocupado termina en el 3001: mirá la dirección que
imprime.

### Apagar

```powershell
docker compose stop                   # todo el Grafana y pgAdmin de este proyecto
```

El chat se apaga cerrando su ventana, que queda minimizada. Si no la encontrás:

```powershell
Get-NetTCPConnection -LocalPort 8377 -State Listen | ForEach-Object { Stop-Process -Id $_.OwningProcess }
```

### Cuando algo falla

Empezá siempre por `scripts\estado_todo.bat`: te dice qué pieza es.

| Lo que ves | Qué significa | Qué hacer |
|---|---|---|
| Grafana abre pero sin datos | Se cayó el túnel | `scripts\ver_tablero.bat` |
| "No se puede acceder a este sitio" en el 3010 | Docker cerrado | `scripts\ver_tablero.bat`, o abrí Docker Desktop |
| Docker tarda mucho | Recién prendiste la PC | Esperá a que Docker Desktop diga que está corriendo |
| El chat dice "No hay servidor" | Falta el servidor | `scripts\abrir_reino.bat` |
| El chat dice "abrí el reino con…" | Abriste el HTML directo | Entrá por `scripts\abrir_reino.bat` |
| El chat dice que bajó el saldo | Quedan menos de US$ 5 | Cargá saldo en <https://platform.deepseek.com> |
| El chat dice que llegó al tope | Pasó US$ 1 este mes | Se libera solo el mes siguiente |
| Telegram: el bot no decidió | Falta clave o saldo, o se cayó | `tools.ops.deepseek` y `tools.ops.status`, arriba |
| `ssh` pide contraseña o no conecta | Falla la clave SSH o el VPS | Probá `ssh $vps`; si no entra, panel de DigitalOcean |
| El bot figura `failed` o `inactive` | Se detuvo | Mirá el log con `journalctl` y después `start` |

### Tareas con el VPS

| Querés | Doble clic en |
|---|---|
| Subir código nuevo | `scripts\deploy_vps.bat` (corre los tests y aborta si algo falla) |
| Comparar tu código con el del VPS | `scripts\verificar_vps.bat` (no toca nada) |
| Sacar un backup de la base | `scripts\backup_vps.bat` |
| Cambiar la clave de DeepSeek | Editá el `.env` y corré `scripts\cargar_clave_deepseek.bat` |
| Cambiar el token de Telegram | Editá el `.env` y corré `scripts\cargar_token_telegram.bat` (abajo) |
| Comprobar que el VPS quedó bien después de reiniciarlo | `scripts\verificar_post_reinicio.bat` (no toca nada) |

#### Reiniciar el VPS (parches de kernel y libc)

Hay que hacerlo cuando el VPS tiene parches instalados que recién entran con un reinicio
(existe `/var/run/reboot-required`; `scripts\verificar_post_reinicio.bat` te lo dice). Desde
acá no se puede: `$VPS_USER` no tiene permiso para `reboot`, a propósito.

**No lo reinicies entre las 16:00 y las 17:30 de Nueva York**, que es cuando decide el bot.
En hora argentina: **de 18:00 a 19:30** mientras en EE.UU. rige el horario de invierno
(desde el primer domingo de noviembre hasta el segundo domingo de marzo) y **de 17:00 a
18:30** el resto del año.

1. Entrá a <https://cloud.digitalocean.com>, abrí el droplet y andá a **Power**.
2. **Turn off** (intenta apagarlo en orden). Esperá a que figure apagado.
3. **Turn on**. No uses *Power cycle*: es como desenchufarlo.
4. Esperá un par de minutos y hacé doble clic en `scripts\verificar_post_reinicio.bat`.
   Espera solo a que el VPS conteste y tiene que terminar en `TODO OK`.

La otra forma, igual de buena: **Access → Recovery Console**, entrá como `root` con su
contraseña y escribí `reboot`. El bot vuelve solo (el servicio está `enabled`) y la
contabilidad se reconstruye de la base: reiniciar no pierde nada.

#### Cambiar el token de Telegram

Hacelo si el token se filtró o si los avisos dejan de llegar. Revocarlo deja al bot sin Telegram hasta que
cargues el nuevo, así que hacé los tres pasos seguidos:

1. En Telegram, abrí **@BotFather**, mandá `/revoke`, elegí el bot (`(nombre del bot en `docs/private/INFRA.md`)`)
   y copiá el token nuevo que te contesta (números, dos puntos y una tira larga).
2. En el `.env` de la PC (carpeta del proyecto) reemplazá el valor de la línea
   `TELEGRAM_BOT_TOKEN=` por el token nuevo. Solo esa línea; guardá.
3. Doble clic en `scripts\cargar_token_telegram.bat`.

El script le pregunta a Telegram si acepta el token **antes** de tocar el VPS, lo copia
al `.env` de allá (solo esa línea, con permisos 600), reinicia el bot y te manda un
mensaje que dice "token nuevo cargado". Hay que reiniciar porque el bot lee el token una
sola vez, al arrancar. Si llega el mensaje, terminaste. Si falla, te dice en qué paso y
sale sin seguir.

**Entre las 16:00 y las 17:30 de Nueva York no reinicia** (es cuando decide el bot): sale
sin tocar nada y te dice a qué hora volver a correrlo. Para probarlo sin cambiar nada:
`scripts\cargar_token_telegram.bat -Probar` (no escribe, no reinicia, no manda mensaje).

### Si prendés una PC nueva

```powershell
python -m venv .venv
.venv\Scripts\pip.exe install -r requirements.txt
scripts\instalar_hooks.bat
```

Te hacen falta además el `.env` (no está en git), tu clave SSH y la maqueta en el Escritorio.
Para que el túnel arranque solo, copiá `scripts\vps_tunnel_hidden.vbs` a la carpeta que abre
Win+R con `shell:startup`, y si la ruta del proyecto cambió, editala adentro de ese archivo.
Lo demás está en el `README.md`.

### Cuándo esto NO alcanza

Que todo esté en verde dice que las piezas están prendidas, no que el bot esté acertando.
Para eso está el tablero, y para el veredicto, el 01/05/2027. Y si el VPS entero se cae,
ningún script de acá lo levanta: hay que entrar al panel de DigitalOcean.


---

## 2. Levantar el entorno desde cero

> Esto sirve para tu PC local. Para el VPS hay un proceso parecido pero más manual (ver §6).

### Pre-requisitos

- Windows 11 con WSL o bash disponible (los comandos de este README usan bash).
- **Python 3.13+** (el bot usa `psycopg3`, no `psycopg2`).
- **PostgreSQL 18** corriendo en `localhost:5432`.
- **Docker Desktop** (para Grafana y pgAdmin).
- Acceso SSH al VPS (para túnel y deploy).

### Paso 2.1 — Clonar y crear venv

```bash
cd d:/Proyectos_Codigo/TradingBots/alpha_bot
python -m venv .venv
.venv/Scripts/pip.exe install --upgrade pip
.venv/Scripts/pip.exe install -r requirements.txt
```

### Paso 2.2 — Configurar `.env`

```bash
cp .env.example .env
# Editar .env y completar:
#   POSTGRES_PASSWORD     ← password real de tu Postgres local
#   GRAFANA_ADMIN_PASSWORD ← lo que quieras
#   GRAFANA_PG_PASSWORD    ← mismo password de Postgres
#   PGADMIN_PASSWORD       ← lo que quieras
#   TELEGRAM_BOT_TOKEN     ← de @BotFather si querés alertas
#   TELEGRAM_CHAT_ID       ← tu chat ID en Telegram
#   BINANCE_API_KEY/SECRET ← solo necesario para live, NO para paper
#   DEEPSEEK_API_KEY       ← solo para el trader DeepSeek; se copia al VPS con
#                            scripts\cargar_clave_deepseek.bat (nunca pegarla en un chat)
```

### Paso 2.3 — Crear la base de datos local

```bash
# Conectarse como superusuario y crear DB + usuario
psql -U postgres -c "CREATE DATABASE alpha_bot;"

# Aplicar schema vía Alembic
.venv/Scripts/python.exe -m alembic upgrade head
```

Si la DB ya existía con tablas (caso de migración desde versión vieja sin Alembic):

```bash
# Marcar la migración como ya aplicada sin re-ejecutarla
.venv/Scripts/python.exe -m alembic stamp head
```

### Paso 2.4 — Levantar Grafana y pgAdmin

**Todo junto, con un doble clic:** `scripts\levantar_todo.bat` levanta el tablero y el chat, y
muestra qué quedó andando. `scripts\estado_todo.bat` mira sin tocar nada. El detalle,
con cada comando y qué hacer cuando algo falla, está en [§1](#1-levantar-todo-sin-ayuda-pc).

**Solo el tablero:**

```
scripts\ver_tablero.bat
```

Doble clic, o desde una consola. Levanta el túnel al VPS, arranca Grafana y abre
el navegador en el tablero de lo que está corriendo
(<http://localhost:3010/d/llm-main>). Es idempotente: si ya está todo arriba, no
duplica nada. El host del VPS lo saca de `VPS_SSH_HOST` en el `.env`.

**A mano, si querés control fino:**

```bash
docker compose up -d grafana-llm      # lo que corre hoy        -> localhost:3010
docker compose up -d grafana-trend    # trend archivado         -> localhost:3013
docker compose up -d grafana-carry    # carry archivado         -> localhost:3012
docker compose up -d grafana-legacy   # futuros archivado       -> localhost:3011
docker compose up -d pgadmin          #                         -> localhost:5050
# user: admin, pass: GRAFANA_ADMIN_PASSWORD del .env
```

Ojo: los tableros leen la base **del VPS**, así que necesitan el túnel levantado
(`scripts\vps_tunnel.ps1`, o directamente `ver_tablero.bat` que ya lo hace).

### Paso 2.5 — Validar que todo arranca

```bash
.venv/Scripts/python.exe -c "
from src.config import load_config
from src import pairs
cfg = load_config()
print(f'Whitelist: {len(pairs.whitelist())} pares')
print(f'Paper trading: {cfg[\"paper_trading\"][\"enabled\"]}')
print(f'Percentile long/short: {cfg[\"signals\"][\"funding_rate\"][\"percentile_long\"]}/{cfg[\"signals\"][\"funding_rate\"][\"percentile_short\"]}')
"
```

Si imprime los valores sin error, el entorno está OK.

---

## 3. Correr el bot en paper local

> Solo si querés probar cambios sin tocar el VPS. **Lo normal es que el bot solo corra en el VPS** y vos uses local para análisis.

```bash
# Inicialización: bajar datos históricos (primera vez, tarda varios minutos)
.venv/Scripts/python.exe -m src.collector --backfill

# Arrancar el bot
.venv/Scripts/python.exe -m src.main
```

El bot imprime en consola y escribe en `logs/alpha_bot.log`. Para detenerlo: `Ctrl+C` o `touch STOP` (graceful, esperá a que cierren las posiciones abiertas).

---

## 4. Operación cotidiana (Grafana + Telegram)

### Levantar el túnel y Grafana (una sola vez por sesión)

Abrí una terminal y dejala corriendo:

```bash
# El túnel SSH (mapea VPS:5432 → localhost:5433)
powershell -File "scripts/vps_tunnel.ps1"
```

En otra terminal:

```bash
# Grafana de lo que corre hoy, leyendo datos del VPS
docker compose up --force-recreate -d grafana-llm
```

Abrí el navegador en `http://localhost:3010`. (O todo junto, con `scripts\ver_tablero.bat`.)

### Alertas en Telegram

Si configuraste `TELEGRAM_BOT_TOKEN` y `TELEGRAM_CHAT_ID` en el `.env` del VPS, recibís push de
lo que mande la estrategia activa. Con el **trader DeepSeek**:

- Inicio/parada del bot (y si está esperando la clave o las 16:30 de Nueva York)
- La decisión del día de las cinco carteras: capital, pesos (un peso negativo es un corto), la
  lectura del mercado de cada cartera de DeepSeek y cuántas búsquedas hicieron las que tienen
  internet
- Avisos que piden que hagas algo: clave rechazada, cuenta sin saldo, tope de gasto del mes
- Resumen semanal (domingos)

La estrategia de funding (archivada) mandaba aperturas/cierres de trade, circuit breaker y un
resumen diario a medianoche UTC.

---

## 5. Tareas periódicas (sweep, discovery, sync)

### Cada 2-3 meses — Re-validar parámetros y pares

```bash
# 1. Asegurarse de tener datos al día
.venv/Scripts/python.exe scripts/sync_db.py --pull

# 2. Sweep de parámetros (puede tardar 30-60 minutos)
.venv/Scripts/python.exe tools/periodic/sweep.py

# 3. Discovery: buscar candidatos nuevos para la whitelist
.venv/Scripts/python.exe tools/periodic/discovery.py --count 50

# 4. Si los parámetros óptimos cambiaron, editar config/sweep_best.yaml
# 5. Si querés rotar la whitelist, editar config/pairs.yaml
# 6. Subir los cambios al VPS (ver §6)
```

### Cada vez que querés mirar datos en pgAdmin/Grafana

```bash
powershell -File "scripts/vps_tunnel.ps1"   # túnel SSH (dejar corriendo)
docker compose up -d                         # Grafana + pgAdmin
```

### Espejo de la DB del VPS a tu local

```bash
# Pull (VPS → local)
.venv/Scripts/python.exe scripts/sync_db.py --pull

# Push (local → VPS) — raramente necesario
.venv/Scripts/python.exe scripts/sync_db.py --push

# Bidireccional
.venv/Scripts/python.exe scripts/sync_db.py
```

---

## 6. Desplegar al VPS

> El VPS es DigitalOcean droplet en `$VPS_HOST`, usuario `$VPS_USER`, repo en `$VPS_DIR/`. Servicio systemd: `alpha-bot.service`.

### Deploy estándar (cambios en código o config)

```bash
# Desde la raíz del proyecto en tu PC:
scp -r src/ tools/ config/ migrations/ alembic.ini $VPS:$VPS_DIR/

# Reiniciar el servicio
ssh $VPS "sudo systemctl restart alpha-bot"

# Ver logs en tiempo real (Ctrl+C para salir)
ssh $VPS "sudo journalctl -u alpha-bot -f"
```

### Deploy con cambio de schema

```bash
# 1. Subir migraciones
scp -r migrations/ $VPS:$VPS_DIR/

# 2. Aplicar migraciones contra la DB del VPS (desde local, vía túnel)
powershell -File "scripts/vps_tunnel.ps1"   # en otra terminal
ALEMBIC_TARGET=vps .venv/Scripts/python.exe -m alembic upgrade head

# 3. Después subir el código que usa el schema nuevo y reiniciar
scp -r src/ $VPS:$VPS_DIR/
ssh $VPS "sudo systemctl restart alpha-bot"
```

### Deploy con cambio de datos (DELETE/INSERT en producción)

> **Regla del Mandamiento 5**: lo que se ejecuta en producción se versiona. Nunca correr SQL a mano.

```bash
# 1. Escribir el script en migrations/data/YYYY_MM_DD_descripcion.py
# 2. Probar con --dry-run en local
.venv/Scripts/python.exe migrations/data/2026_05_10_clean_xyz.py --dry-run

# 3. Aplicar en local primero
.venv/Scripts/python.exe migrations/data/2026_05_10_clean_xyz.py

# 4. Si OK, subir y aplicar en VPS
scp migrations/data/2026_05_10_clean_xyz.py $VPS:$VPS_DIR/migrations/data/
ssh $VPS ".venv/bin/python migrations/data/2026_05_10_clean_xyz.py"
```

---

## 6.5. Bootstrap del VPS (primera vez o reconstrucción)

> Sección que sirve si el VPS muere y hay que armar uno nuevo desde cero.
> El VPS actual ya está configurado — esto es para reconstruir, no para uso normal.

### Paso 6.5.1 — Crear el droplet

- **Provider**: DigitalOcean (cualquier provider con Ubuntu LTS sirve).
- **Specs mínimas**: 2 GB RAM, 1 vCPU, 50 GB SSD. El bot consume poco; la DB es lo que necesita disco.
- **OS**: Ubuntu 22.04 LTS o 24.04 LTS.
- **Región**: cercana a Binance (Frankfurt, Singapur, o Nueva York). Latencia <100ms al endpoint de Binance.
- **SSH key**: agregar tu clave pública al droplet en el momento de creación. NO usar password.
- **IP fija**: anotala. La vas a whitelistear en Binance cuando pases a live.

### Paso 6.5.2 — Crear el usuario `$VPS_USER`

```bash
# Conectarse como root la primera vez
ssh root@<IP_DEL_VPS>

# Crear usuario sin shell de root
adduser $VPS_USER
usermod -aG sudo $VPS_USER

# Copiar la SSH key del root al $VPS_USER
mkdir -p $VPS_HOME/.ssh
cp ~/.ssh/authorized_keys $VPS_HOME/.ssh/
chown -R $VPS_USER:$VPS_USER $VPS_HOME/.ssh
chmod 700 $VPS_HOME/.ssh
chmod 600 $VPS_HOME/.ssh/authorized_keys

# Salir, ahora entrás como $VPS_USER
exit
ssh $VPS
```

### Paso 6.5.3 — Instalar dependencias del sistema

```bash
sudo apt update && sudo apt upgrade -y
sudo apt install -y python3.13 python3.13-venv python3.13-dev \
                    postgresql-18 postgresql-contrib-18 \
                    git build-essential libpq-dev
```

> Si la versión de Python en los repos es menor a 3.13, agregá el PPA de deadsnakes:
> `sudo add-apt-repository ppa:deadsnakes/ppa && sudo apt update`.

### Paso 6.5.4 — Configurar PostgreSQL

```bash
# Crear DB y permisos
sudo -u postgres psql <<EOF
CREATE DATABASE alpha_bot;
ALTER USER postgres PASSWORD '<PONER_PASSWORD_FUERTE>';
EOF

# Por defecto Postgres solo escucha en localhost — eso es lo que querés.
# El acceso desde tu PC es vía túnel SSH (no exponer Postgres a Internet nunca).

# Verificar que arranca
sudo systemctl enable postgresql
sudo systemctl start postgresql
sudo systemctl status postgresql
```

### Paso 6.5.5 — Clonar el repo y crear el venv

```bash
cd ~
git clone <URL_DEL_REPO> alpha_bot
cd alpha_bot

python3.13 -m venv .venv
.venv/bin/pip install --upgrade pip
.venv/bin/pip install -r requirements.txt
```

### Paso 6.5.6 — Configurar el `.env` del VPS

```bash
cp .env.example .env
nano .env
```

Llenar:
- `POSTGRES_PASSWORD`: el que pusiste en el paso 6.5.4
- `TELEGRAM_BOT_TOKEN` y `TELEGRAM_CHAT_ID`
- Dejar `BINANCE_API_KEY` y `BINANCE_API_SECRET` vacíos hasta pasar a live (paper trading no los necesita)

### Paso 6.5.7 — Aplicar el schema y backfill inicial

```bash
# Schema
.venv/bin/python -m alembic upgrade head

# Backfill de datos históricos. Tarda según cuántos pares tenga la whitelist
# (config/pairs.yaml): hoy son 2 (BTC y ETH), no los 8 de la estrategia vieja.
.venv/bin/python -m src.collector --backfill
```

### Paso 6.5.8 — Crear el servicio systemd

Crear el archivo `/etc/systemd/system/alpha-bot.service`:

```bash
sudo nano /etc/systemd/system/alpha-bot.service
```

Contenido:

```ini
[Unit]
Description=Alpha Bot — funding rate trading bot
After=network.target postgresql.service
Wants=postgresql.service

[Service]
Type=simple
User=$VPS_USER
WorkingDirectory=$VPS_DIR
Environment="PYTHONUNBUFFERED=1"
ExecStart=$VPS_DIR/.venv/bin/python -m src.main
Restart=on-failure
RestartSec=30
StandardOutput=journal
StandardError=journal

[Install]
WantedBy=multi-user.target
```

Activar y arrancar:

```bash
sudo systemctl daemon-reload
sudo systemctl enable alpha-bot
sudo systemctl start alpha-bot

# Ver logs en vivo
sudo journalctl -u alpha-bot -f
```

### Paso 6.5.9 — Configurar firewall

```bash
sudo ufw allow OpenSSH
sudo ufw enable
sudo ufw status
# Postgres NO se expone — el acceso es solo vía túnel SSH al puerto 5432 local del VPS.
```

### Paso 6.5.10 — (Opcional) Backup automático

Crontab del usuario `$VPS_USER`:

```bash
crontab -e
```

Agregar línea:

```
# Backup diario de la DB a las 3 AM (mantener últimos 14 días)
0 3 * * * pg_dump alpha_bot | gzip > ~/backups/alpha_bot_$(date +\%Y\%m\%d).sql.gz && find ~/backups/ -name "alpha_bot_*.sql.gz" -mtime +14 -delete
```

```bash
mkdir -p ~/backups
```

### Verificación final

Desde tu PC, levantá el túnel y verificá que ves los datos:

```bash
powershell -File "scripts/vps_tunnel.ps1"
.venv/Scripts/python.exe scripts/sync_db.py --pull
```

Si trae datos → el VPS está listo.

---

## 7. Detener el bot sin perder trades

### Graceful shutdown (recomendado)

Le decís al bot "deja de abrir nuevas posiciones, esperá que cierren las abiertas, después apagate":

```bash
ssh $VPS "touch $VPS_DIR/STOP"
```

El bot detecta el archivo `STOP` y hace shutdown limpio. Te avisa por Telegram cuando termina. Después de eso podés:

```bash
ssh $VPS "sudo systemctl stop alpha-bot && rm $VPS_DIR/STOP"
```

### Detener inmediatamente (forzado)

> Solo en emergencia. Las posiciones abiertas quedan abiertas en Binance.

```bash
ssh $VPS "sudo systemctl stop alpha-bot"
```

### Reiniciar el bot

```bash
ssh $VPS "sudo systemctl restart alpha-bot"
```

### Ver estado del servicio

```bash
ssh $VPS "sudo systemctl status alpha-bot"
```

---

## 8. Recovery y backups

### Backup de la DB del VPS

```bash
# Desde el VPS (snapshot completo, comprimido)
ssh $VPS "pg_dump alpha_bot | gzip > ~/alpha_bot_backup_$(date +%Y%m%d).sql.gz"

# Bajarlo a tu PC
scp $VPS:~/alpha_bot_backup_*.sql.gz ./backups/
```

### Restaurar la DB desde backup

```bash
# En el VPS:
ssh $VPS
gunzip -c alpha_bot_backup_YYYYMMDD.sql.gz | psql alpha_bot
```

### Reconstruir la DB desde cero

Si el VPS muere y no tenés backup pero sí el código:

```bash
# 1. Levantar Postgres en el VPS nuevo
# 2. Crear DB vacía
createdb alpha_bot

# 3. Aplicar schema vía Alembic
.venv/bin/python -m alembic upgrade head

# 4. Backfill de datos históricos (tarda ~30-60 minutos)
.venv/bin/python -m src.collector --backfill

# 5. Iniciar el bot
sudo systemctl start alpha-bot
```

### Reset del circuit breaker

Si el circuit breaker se activó y querés desactivarlo a mano:

```bash
# Conectarse a la DB del VPS
ssh $VPS "psql alpha_bot -c 'DELETE FROM circuit_breaker_state;'"
ssh $VPS "sudo systemctl restart alpha-bot"
```

### Descongelar un par freezeado

```bash
ssh $VPS "cd alpha_bot && .venv/bin/python tools/ops/manual_trade.py unfreeze BTC/USDT:USDT"
```

---

## 9. Pasar de paper a live (cuando llegue el momento)

> **Antes de hacer esto, leer §11 de CLAUDE.md (criterios para pasar a live).**
> No es solo cambiar un flag — implica decisiones de plata real.

### Checklist antes de apretar el botón

- [ ] ~~Mínimo 30 trades cerrados con PF > 1.3, edge > 0.5%, MaxDD < 18%.~~
      **Estos criterios son de la estrategia de funding, que murió en junio de 2026.**
      Hablan de trades cerrados y Profit Factor: conceptos de una estrategia de
      entradas y salidas discretas. El trend following (archivado el 02/11/2026,
      lo único validado para real) tiene posiciones que duran meses, así que no le
      aplican: sus criterios están en `CLAUDE.md` > "Criterios para Pasar a Live",
      separados a propósito entre **plomería** (lo único que un paper corto puede
      validar) y **estadístico** (hacen falta ~4,7 años para distinguir señal de
      suerte). Lo que corre hoy, el trader DeepSeek, **no va a live por diseño**:
      su pre-registro lo prohíbe, salga como salga.
- [ ] Refactor de Sesión 2 hecho (deduplicar, partir archivos grandes).
- [ ] Tests mínimos verdes (Sesión 3).
- [ ] Balance inicial real definido (empezar chico: $200-500).
- [ ] API keys de Binance creadas con permisos **solo Spot trading** (el trend opera spot; sin Futures), **withdrawal DESHABILITADO**, IP del VPS whitelisteada. Hasta el 02/09/2026 decía "solo Futures": era la instrucción del bot de funding, muerto en junio.
- [ ] Plan de fallback: si pierde X% en Y días, vuelve a paper sin discusión.

### Pasos técnicos

```bash
# 1. Configurar API keys reales en el .env del VPS
ssh $VPS "vim $VPS_DIR/.env"
# Editar:
#   BINANCE_API_KEY=...
#   BINANCE_API_SECRET=...

# 2. Cambiar paper_trading.enabled a false en config/user.yaml
vim config/user.yaml
# paper_trading:
#   enabled: false
#   initial_balance: 1000.0  # Esto se ignora en live, usa balance real

# 3. Subir el .env y config nuevo al VPS
scp config/user.yaml $VPS:$VPS_DIR/config/

# 4. Reiniciar y monitorear de cerca
ssh $VPS "sudo systemctl restart alpha-bot"
ssh $VPS "sudo journalctl -u alpha-bot -f"
```

---

## 10. Troubleshooting común

### "Cannot connect to VPS DB" al correr `sync_db.py`

El túnel SSH no está activo. Levantarlo:

```bash
powershell -File "scripts/vps_tunnel.ps1"
```

### Grafana muestra "no data"

Posibles causas en orden:
1. El túnel SSH se cayó. Re-lanzar `vps_tunnel.ps1`.
2. El bot está parado. `ssh $VPS "sudo systemctl status alpha-bot"`.
3. La datasource de Grafana apunta a la DB equivocada. Ver `grafana/provisioning/datasources/postgres.yml` (debe ser `host.docker.internal:5433`).

### El bot no abre trades a pesar de que hay señales

Mirar en orden:
1. **Circuit breaker activo**: `psql -c "SELECT * FROM circuit_breaker_state;"`. Si hay rows, está frenado.
2. **Pares freezeados**: `psql -c "SELECT * FROM frozen_pairs;"`.
3. **Liquidez insuficiente**: el filtro requiere $20M de volumen 24h. Pares con poca actividad lo bloquean.
4. **Slots ocupados**: máximo 3 posiciones abiertas. Si hay 3, no abre más hasta que cierre una.

### Errores de import después de un deploy

Verificar que se subieron las carpetas correctas:

```bash
ssh $VPS "ls $VPS_DIR/"
# Debe ver: src/  config/  tools/  migrations/  alembic.ini
```

Si falta `config/` o `src/pairs.py`, el deploy no incluyó las carpetas nuevas. Re-correr el `scp` de §6.

### `alembic upgrade head` falla con "table already exists"

La DB tenía las tablas pero no el registro de Alembic. Marcarlas como aplicadas:

```bash
.venv/Scripts/python.exe -m alembic stamp head
```

### El sweep tira "no data"

La DB local no tiene datos backfilleados. Correr el pull primero:

```bash
.venv/Scripts/python.exe scripts/sync_db.py --pull
```

### Cómo verificar que TODOS los componentes del collector están vivos

`systemctl is-active alpha-bot` devuelve `active` aunque algunos sub-componentes del collector estén caídos (ver §10.X — incidente del collector zombie). Para chequear de verdad:

```bash
# En el VPS, ver que TODOS los loops del collector arrancaron:
ssh $VPS "journalctl -u alpha-bot --since '5 minutes ago' --no-pager | grep -iE 'All collectors running'"
```

Debe aparecer:
- `All collectors running. Press Ctrl+C to stop.` ← collector arrancó completo

Si ves "Collector shut down cleanly" pocos segundos después del start sin haber visto "All collectors running", el collector crasheó en setup. Mirar `logs/alpha_bot.log` buscando `Traceback`.

Para chequear freshness de cada tabla (la prueba empírica):

```bash
ssh $VPS "cd $VPS_DIR && .venv/bin/python -c \"
import asyncio
from src.config import load_config
from src import db
async def main():
    cfg = load_config()
    await db.init_pool(cfg)
    tables = [
        ('funding_rates', 'timestamp'),
        ('open_interest', 'timestamp'),
        ('candles', 'timestamp'),
    ]
    for tbl, col in tables:
        row = await db.fetch_one(f'SELECT MAX({col}) as last FROM {tbl}')
        print(f'{tbl}: ultimo = {row[\\\"last\\\"]}')
    await db.close_pool()
asyncio.run(main())
\""
```

Las tres tablas tienen que estar al día. Si alguna está atrasada más de unas horas, hay un loop del collector caído.

### 10.X — Incidente histórico: el collector zombie (15/04/2026 — 27/05/2026)

Durante **42 días** el bot operó con 4 de los 5 loops del collector caídos sin que nadie lo notara. El proceso de systemd estaba `active`, las señales se generaban normal, los trades se abrían y cerraban con precios reales, Telegram avisaba todo — por afuera era indistinguible de un bot sano.

**Causa**: un `NameError: data_cfg is not defined` en `src/collector/main.py` que el `try/finally` tragaba en silencio. Solo `_funding_loop` (primero en la lista de tasks) alcanzaba a arrancar antes del error y quedaba corriendo como task "huérfana" del `asyncio.wait`.

**Por qué sobrevivió**: el funding rate es lo único que la estrategia necesita para decidir trades. Los precios para SL/TP los toma directo Binance live. OI/candles/liquidations alimentan paneles de Grafana y al sensor C, ninguno bloquea decisiones de trading.

**Cómo se detectó**: code review previa a un deploy. Comparando timestamps de tablas se vio que `open_interest` y `candles` no se actualizaban desde el 15-abril mientras `funding_rates` estaba al día. El último `"All collectors running"` en `logs/alpha_bot.log` era del 15-abril 18:08.

**Fix** (en `src/collector/main.py`):
1. Restaurar `data_cfg = cfg["data"]` después del bloque de monitoring de pares.
2. Cambiar el `try/finally` por `try/except/finally` que loggee con `exc_info=True` antes del raise. Si vuelve a crashear por otra razón, esta vez aparece el traceback en logs.

**Lección operativa**: NUNCA confíes en `systemctl is-active` como métrica de salud del bot. Chequeá freshness de tablas (comando del bloque anterior) al menos semanalmente.

Análisis completo en [postmortems/2026-04-15_collector_zombie.md](postmortems/2026-04-15_collector_zombie.md).

---

## 10.5. Monitoreo operativo (Fase 1, 27/05/2026)

Después del incidente del collector zombie, se agregaron dos herramientas para que problemas similares se detecten en horas, no en 42 días.

### Healthcheck horario con alertas Telegram

Script `tools/ops/healthcheck.py` que corre cada hora en cron en el VPS. Chequea:

- **Freshness de tablas críticas** (`funding_rates`, `open_interest`, `candles`): si alguna se atrasa más del umbral, alerta.
- **Proceso del bot**: que `alpha-bot.service` esté `active`.
- **Errores recientes en log**: si las últimas 1000 líneas de `logs/alpha_bot.log` tienen >10 errores, alerta.

Para evitar spam, recuerda en la tabla `healthcheck_alerts` qué alertas ya disparó. Cooldown por alerta: 12h.

```bash
# Ejecutar manualmente (alerta por Telegram si encuentra issues):
ssh $VPS "cd $VPS_DIR && .venv/bin/python -m tools.ops.healthcheck"

# Solo imprimir reporte sin alertar:
ssh $VPS "cd $VPS_DIR && .venv/bin/python -m tools.ops.healthcheck --report"

# Ver historial de alertas del último día:
ssh $VPS "tail -50 $VPS_DIR/logs/healthcheck.log"
```

**Cron instalado**: `0 * * * * cd $VPS_DIR && .venv/bin/python -m tools.ops.healthcheck >> logs/healthcheck.log 2>&1`

### Estado consolidado del bot (`status.py`)

Script `tools/ops/status.py` que imprime en una sola pantalla: systemd status, freshness de cada tabla, equity/cash/drawdown, posiciones abiertas, frozen pairs, último signal cycle, alertas pendientes.

Reemplaza el ritual previo de ejecutar 5+ comandos distintos (systemctl + journalctl + SQL queries + ss -tnp + stat) para entender qué está haciendo el bot.

```bash
# Pretty print (uso normal):
ssh $VPS "cd $VPS_DIR && .venv/bin/python -m tools.ops.status"

# Output JSON (para scripts):
ssh $VPS "cd $VPS_DIR && .venv/bin/python -m tools.ops.status --json"
```

**Cuándo usarlo**: cada vez que querés ver "¿está bien el bot?" sin abrir Grafana. Es lo primero que conviene correr al empezar el día.

### Suite de tests

La cantidad no se escribe acá (se desactualiza): la dice `pytest --collect-only -q`. Los tests están separados en cuatro grupos por intención (cada uno tiene su propio README con el índice de qué protege cada archivo):

- **`tests/`** — las estrategias (el trader DeepSeek que **corre hoy** y el trend archivado) y el motor de simulación.
- **`tests/health/`** — salud del **código operativo** del bot. Un fallo = el bot tiene un bug.
- **`tests/stress/`** — validación **estadística** de las herramientas de análisis. Un fallo = una herramienta da resultados engañosos (look-ahead bias, Monte Carlo mal calculado).
- **`tests/e2e/`** — contra un PostgreSQL de verdad, en una base efímera. Corren con `pytest -m e2e`; el hook corre todos los demás.

**Corren solos antes de cada commit** vía `scripts/hooks/pre-commit`, que aborta el commit si algo falla. Se activa una vez por clon con `scripts/instalar_hooks.bat`.

```bash
# Correr toda la suite (rápido, unos segundos)
.venv/Scripts/python.exe -m pytest

# Solo salud del código operativo
.venv/Scripts/python.exe -m pytest tests/health

# Solo validación estadística de la estrategia
.venv/Scripts/python.exe -m pytest tests/stress

# Solo tests críticos del risk management
.venv/Scripts/python.exe -m pytest tests/health/test_circuit_breaker.py tests/health/test_frozen_pairs.py tests/health/test_executor_open_position.py tests/health/test_can_open_trade.py
```

**Antes de cualquier deploy, correr la suite completa.** Si algún test falla, NO deployar hasta entender por qué.

**`tests/health/` — salud del código operativo:**

| Archivo | Qué valida |
|---|---|
| `test_circuit_breaker.py` | Freno de emergencia: trigger, expiration, persistencia DB, idempotencia |
| `test_frozen_pairs.py` | Freeze tras 5 SL, racha rota por TP, las 3 condiciones de unfreeze, alerta única |
| `test_executor_open_position.py` | Cálculo de quantity SIN leverage (guardia anti-bug), SL/TP, fees, metadata |
| `test_can_open_trade.py` | Gatekeeper: 7 chequeos en orden, short-circuit, happy path |
| `test_collector_startup.py` | Detecta bugs estilo "collector zombie" (NameErrors latentes) |
| `test_logging_format.py` | Formatter JSON, scrubbing de credenciales |
| `test_portfolio_accounting.py` | Cash + stakes + PnL invariantes |
| `test_strength_formula.py` | Cálculo de strength parametrizado sobre 6 pares de percentiles |
| `test_metrics.py` | PF, win rate, edge per trade, drawdown |
| `test_pairs_registry.py` | Whitelist, approved, blacklist |
| `test_exit_logic.py` | SL/TP/time exits |

**`tests/stress/` — validación estadística:**

| Archivo | Qué valida |
|---|---|
| `test_sweep_strict_walkforward.py` | Walk-forward sin look-ahead bias (señales del fold N dentro del test window N) |
| `test_monte_carlo.py` | Bootstrap, risk of ruin (funciones puras del Monte Carlo) |

**Lo que NO cubren** (no falsa confianza):
- Errores reales de conexión a Binance (timeouts, rate limits).
- Race conditions entre `manual_trade.py` y el bot.
- Live mode del executor con ccxt real.
- Decisiones de estrategia equivocadas (tests validan que el código hace lo que dice, no que la decisión sea correcta).

**Documentación completa** del approach de testing: `docs/guia_alpha_bot.tex`, sección "Tests automáticos del bot".

---

---

## 11. Performance esperada (referencia para vigilar)

> **Lo que sigue en esta sección es de la estrategia de funding, que murió en junio de 2026.**
> Se conserva como registro. Las varas vigentes son otras:
>
> - **Trader DeepSeek (lo que corre hoy)**: no tiene "performance esperada" a propósito. Su vara
>   son las predicciones de "sube mañana" de la cartera 1 a los 180 días (≥55% de aciertos, IC por
>   bootstrap por días que excluya el 50%, Brier < 0,250 y mejor que la cartera 2). El capital es
>   informativo. Detalle en el [pre-registro](../reports/experimentos/04_trader_deepseek.md).
> - **Trend following (archivado)**: 15–25% anual esperable, caída máxima −25% (números de la
>   guía, sección del trend). Con la comisión real de spot (0,12% por lado, corregida el
>   02/11/2026) el backtest da ~0,7 puntos menos por año: 32,7% en vez de 33,3%.
>
> Las métricas esperadas de la estrategia de funding (sweep del 28/05/2026, qué vigilar, criterios de go-live de entonces) se movieron a [ARCHIVED_STRATEGIES.md](ARCHIVED_STRATEGIES.md).

---

## 13. Glosario

> Términos del proyecto en una línea cada uno. Para devs sin background de trading.

### Trading

- **Funding rate**: tasa que pagan los traders apalancados en futuros perpetuos cada 8h. Si está alta, los longs pagan a los shorts; si baja, al revés. Se mide en %.
- **Cumulative funding**: suma de los últimos N readings de funding rate (en este bot, 3 readings = 24h).
- **Mean reversion**: hipótesis de que valores extremos tienden a volver al promedio. La estrategia del bot.
- **Long / Short**: posición que apuesta a que el precio sube (long) o baja (short).
- **Leverage**: multiplicador del tamaño de la posición. El bot usa 1x (sin apalancamiento real).
- **Stake**: cantidad de dinero comprometida en un trade.
- **Slippage**: diferencia entre el precio esperado y el ejecutado. El bot lo asume en 0.02%.

### Métricas

- **PF (Profit Factor)**: suma de ganancias dividida por suma de pérdidas. PF > 1 = rentable. Threshold para live: 1.3.
- **Win rate**: % de trades que cierran en ganancia. La estrategia espera ~37% (asimétrica: pocas ganadoras grandes).
- **Edge**: ganancia promedio por trade en %. Threshold para live: 0.5%.
- **Drawdown (DD)**: caída desde el peak de equity. **MaxDD** es la mayor caída registrada.
- **Equity**: valor total del portfolio (cash + posiciones abiertas valorizadas a precio de mercado).

### Estrategia y filtros

- **P15 / P97**: percentil 15 y 97 de la distribución histórica de cumulative funding. Si el actual cae fuera de estos thresholds, se genera señal.
- **Strength**: medida de qué tan extrema es una señal. Hoy en escala 0-100 (más alta = más fuerte). Decide qué trade abrir cuando hay competencia por slots.
- **SL (Stop Loss)**: precio al que se cierra la posición automáticamente para limitar pérdida. Hoy 1.5%.
- **TP (Take Profit)**: precio al que se cierra automáticamente al alcanzar la ganancia objetivo. Hoy 8%.
- **Min/Max hold**: tiempo mínimo/máximo en posición. Hoy 8h / 24h.
- **Whitelist**: lista de pares que el bot opera. Vive en `config/pairs.yaml`.
- **Approved pairs**: universo de candidatos para sweep y discovery (más amplio que whitelist).
- **Permanent blacklist**: pares confirmados como manipulados, nunca vuelven (ARIA, SIREN, RIVER).

### Sistema

- **Sweep**: optimización exhaustiva de parámetros con walk-forward validation.
- **Walk-forward**: técnica que entrena en un período histórico y testea en el período siguiente, repitiendo la ventana. Evita el overfitting.
- **Discovery**: proceso trimestral para descubrir candidatos nuevos para la whitelist.
- **Backfill**: bajar datos históricos de Binance para llenar la DB.
- **Circuit breaker**: mecanismo que detiene el bot si la pérdida diaria/total supera un threshold.
- **Frozen pair**: par bloqueado temporalmente tras 5 SL consecutivos sin TP/time intermedio.
- **Paper trading**: modo simulado donde el bot opera con balance virtual pero precios reales de Binance.
- **Live trading**: modo real con dinero verdadero.
- **Signal loop / Exit loop**: los dos ciclos concurrentes del bot (1h y 2min respectivamente).

### Infra

- **Túnel SSH**: redirección de puerto local a un puerto del VPS para acceder a Postgres del servidor desde tu PC.
- **systemd**: el sistema de servicios de Linux. El bot corre como `alpha-bot.service`.
- **Alembic**: framework de migraciones de schema para SQLAlchemy/Postgres. Controla la versión de las tablas.
- **psycopg3**: driver de Postgres para Python (sucesor de psycopg2). El bot usa esta versión.
- **Graceful shutdown**: apagado limpio del bot esperando que cierren las posiciones abiertas (creando archivo `STOP`).

---

---

## Convenciones del proyecto

- **Python 3.13+**. `ruff` y `mypy` configurados en `pyproject.toml` (el hook de pre-commit corre ruff, informativo).
- **DB**: PostgreSQL 18, `psycopg3` (no `psycopg2`).
- **Logs**: `logs/alpha_bot.log` rotado por systemd journal en el VPS.
- **Timezone**: todo internamente en UTC. Las queries muestran hora local solo en displays.
- **Paths**: el cwd siempre es la raíz del proyecto cuando corrés un script. Los `.venv/Scripts/python.exe tools/X/Y.py` esperan eso.

## Archivos que NO subir nunca

- `.env` (tiene passwords y API keys reales)
- `logs/`
- `__pycache__/`
- `.venv/`
- `reports/sweeps/*.csv`, `reports/pair_ranking/*.csv`, `reports/archive/*` (outputs locales, se regeneran)

Estos están en `.gitignore`. Si tocás un archivo nuevo y duda si va a git, primero verificá.

## Contacto y links

- VPS: `$VPS` (DigitalOcean droplet; datos en `docs/private/INFRA.md`)
- Telegram: el bot de alertas (nombre en `docs/private/INFRA.md`)
- Grafana local: `http://localhost:3010`
- pgAdmin local: `http://localhost:5050`
