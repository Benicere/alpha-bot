# Inventario de fallas — el camino que mueve plata

> **Fase 1 de 6.** No se escribió ni un test todavía: esto es el mapa de dónde
> puede romperse, medido, para decidir qué se prueba y qué se arregla.
>
> Fecha: 10/09/2026. Alcance: `src/trend/loop.py`, `live.py`, `portfolio.py` —
> el código que hoy corre en el VPS y decide sobre $1.066.

## El método, y por qué no alcanza con leer el código

Cada ítem de acá **se ejecutó**. Un inventario escrito leyendo el código
describe lo que uno *cree* que pasa, y este proyecto ya sabe cómo termina eso:
el backtest que asumía el stop loss apagado se leía perfecto.

Dos de los hallazgos de abajo resultaron distintos de lo que la lectura sugería.
Uno era menos grave (F1-B: la contabilidad cierra sola). El otro, mucho más
grave: no da una orden imprecisa, **da la orden inversa**.

## La familia de bug que se busca

El carry mostró **+$3,86 de equity cuando el real era +$0,03**. La causa no fue
un error de cálculo: fue que parte del estado vivía solo en memoria y cada
reinicio se lo comía. La pregunta que ordena este inventario es siempre la
misma: *si el proceso muere acá, ¿el sistema queda mintiendo?*

---

## Ordenado por consecuencia, no por probabilidad

### 🔴 F1-E · Falta el precio de UN símbolo y el bot opera al revés

**El peor de todos, y el único que puede pasar hoy en paper.**

`get_prices()` (`live.py:80`) arma un diccionario y **los símbolos que fallan
simplemente no entran**. El ciclo (`loop.py:110`) solo corta si faltan *todos*:

```
if not precios:      # <- solo se protege del caso "no vino ninguno"
```

Con dos símbolos y uno fallando, el bot sigue como si nada. Medido con
`core.rebalance_orders`, el código real, sobre una cartera de $2.200
(0,01 BTC + 0,5 ETH + $200 en efectivo) y un objetivo de mitad y mitad:

| | Con los dos precios | Falta el de ETH |
|---|---|---|
| Equity | $2.200,00 | **$700,00** |
| Peso de ETH | 0,682 | **0,0** |
| Orden BTC | +$600,00 | **−$150,00** |
| Orden ETH | −$400,00 | **+$350,00** |

**Las órdenes se invierten.** Con la información correcta el bot vende ETH y
compra BTC. Sin el precio de ETH vende BTC y **compra $350 más del ETH que ya
tiene** — porque `current_weights()` usa `prices.get(s, 0.0)` y concluye que no
tiene nada de ETH.

- **Cuánto cuesta**: dos órdenes en la dirección equivocada, más los costos de
  las dos. Sobre esta cartera, ~$750 mal asignados y ~$1,20 de comisiones.
- **¿El bot se da cuenta?** **No.** El ciclo siguiente rebalancea de nuevo y
  deshace el desastre — pagando otra vez los costos. En el log no queda más que
  un `WARNING` de "no se pudo leer el precio".
- **Arreglo**: si falta el precio de cualquier símbolo del universo, no operar.
  No es una idea nueva: es exactamente el candado de `MAX_STALENESS_DAYS` que el
  bot ya tiene para los datos viejos. Mejor esperar una hora que operar a ciegas.

**ARREGLADO el 10/09/2026 (fase 4).** Verificado de punta a punta: con el precio
de ETH ausente el ciclo emite **cero órdenes** donde antes emitía dos invertidas.
Un cero cuenta como faltante, porque un cero no es un precio sino una falla
disfrazada de número.

**Decisión de diseño: operar y registrar tienen criterios distintos.** El ciclo
diario exige *todos* los precios; el snapshot horario registra con los que haya y
**avisa** que el número es parcial. Un snapshot que falta es un hueco en el
gráfico y en el historial de picos —lo que costó F1-C—; un snapshot incompleto es
un dato de menos. Una orden equivocada es plata.

### 🔴 F1-A · En live: la orden se ejecuta y el proceso muere antes del registro

`execute_order()` llama a `create_market_order()` (`live.py:171`) y **después**
hace el `INSERT` (`live.py:180`). Entre las dos no hay nada que las ate.

Si el proceso muere en el medio, la plata se movió en Binance y `trend_trades`
no lo sabe. Al reiniciar, el portfolio se reconstruye desde esa tabla: **el bot
cree tener un efectivo que ya gastó y no sabe que tiene el activo.**

- **Cuánto cuesta**: el monto entero de la orden.
- **¿El bot se da cuenta?** No. Y no puede: su única fuente de verdad es la
  tabla donde el registro falta.
- **Hoy no está sangrando**: el bot corre en paper, donde no hay orden real que
  perder. Es deuda que se cobra el día que se pase a real.
- **ATENUADO el 10/09/2026 (fase 4)**: `reconciliar_con_el_exchange()` compara
  al arrancar lo que la base dice contra lo que Binance dice, y avisa por
  Telegram si no cuadran. Tolerancia del 2% para el polvo de redondeo.

  **No es un arreglo, es un detector, y la distinción importa.** El agujero sigue
  ahí: el exchange es un sistema externo y no hay forma de atar la orden y el
  `INSERT` en una sola operación. Escribir primero y operar después solo cambia
  el problema por su simétrico —una orden registrada que nunca se ejecutó—, que
  es igual de malo. Lo que cambió es que ahora se nota al arrancar en vez de no
  notarse nunca.

  **Y solo aplica en live**: en paper devuelve vacío sin consultar, porque no hay
  posiciones reales contra las cuales comparar. Fingir que se reconcilió daría
  una tranquilidad falsa.

### 🟠 F1-D · El candado del precio está en el llamador, no donde se hace la cuenta

`execute_order()` calcula `qty = usd / price` **sin validar el precio**. Medido:

| Precio | Resultado |
|---|---|
| `0.0` | `ZeroDivisionError` — se cae el ciclo entero |
| `-100.0` | `qty = -5.0` — una cantidad negativa, en silencio |

Hoy el loop filtra antes (`if not px`, que atrapa `None` y `0.0`), así que
**no es explotable desde el camino actual**. Pero la protección vive en el
llamador: cualquier llamador nuevo —una herramienta de operación manual, un
script de emergencia— no la hereda.

- **Cuánto cuesta**: hoy nada. Es una trampa puesta para el futuro.
- **ARREGLADO el 10/09/2026 (fase 4)**: `execute_order` valida el precio donde
  hace la división (cero, negativo y NaN). El candado dejó de vivir en el
  llamador.

### 🟡 F1-C · Se pierde el snapshot y el drawdown reportado encoge

Si el proceso muere después de operar pero antes de `snapshot()`, no se pierde
plata: la contabilidad se reconstruye desde `trend_trades`. Pero `peak_equity`
sale de `MAX(peak_equity)` de `trend_snapshots` (`portfolio.py:53`), así que un
pico no registrado **baja el drawdown que se reporta**.

- **Cuánto cuesta**: nada directo. Pero uno de los criterios de riesgo para
  pasar a dinero real es *"caída máxima < 35%"*, y se mide con ese número. Un
  drawdown subestimado es un freno que no frena.
- **Es un sensor que miente**, la misma familia que el umbral de velas a 4
  minutos de la falsa alarma.

**ARREGLADO el 10/09/2026 (fase 3).** Medido antes: con un pico real de $2.799 y
el proceso muerto antes de guardarlo, tras reiniciar el bot recordaba $2.000.
Con BTC cayendo a 40.000 el drawdown real era **35,7%** y el reportado **10,1%**:
el criterio "caída máxima < 35%" no se disparaba.

El arreglo reconstruye el pico también desde el **máximo equity registrado**.
`peak_equity` es un acumulador y se pierde; el `equity` de cada fila es un hecho
que quedó anotado. Verificado en los tres casos donde el pico llegó a una fila.

**Hasta dónde llega, medido**: si el pico ocurrió *entre* dos snapshots y ninguna
fila lo vio, no quedó registrado en ningún lado y no hay forma de recuperarlo. El
bot toma un snapshot por hora, así que **la ventana ciega es de hasta 60 minutos**.
Se pasó de "se puede perder todo el historial de picos" a "se puede perder lo que
pasó en una hora". No se eliminó: se acotó. Decirlo importa, porque un arreglo del
que se cree que cubre más de lo que cubre es peor que no tenerlo.

### 🟢 F1-B · Morir a mitad del rebalanceo: **esto ya está bien**

Con dos órdenes en un ciclo y el proceso muriendo en la segunda, la primera ya
está en la base. Medido: efectivo $499,50, tenencias 0,01 BTC, equity $999,50
sobre $1.000 iniciales. **Cierra.**

La cartera queda a medio rebalancear, pero el sistema **no miente**, y el ciclo
del día siguiente completa lo que falta. Es exactamente lo que el carry no hacía,
y es mérito de la decisión de derivar todo de `trend_trades`.

Se documenta como hallazgo igual: **saber qué está bien vale tanto como saber
qué está mal**, y esto es lo que hay que proteger de una refactorización futura.

---

## Qué se arregla y qué no

| # | Falla | Consecuencia | Decisión |
|---|---|---|---|
| F1-E | Órdenes invertidas por precio faltante | Plata, hoy, en paper | ✅ **Arreglado** (fase 4) |
| F1-A | Orden ejecutada sin registrar | Plata, solo en live | ⚠️ **Detectado, no resuelto** (fase 4) |
| F1-D | División sin validar el precio | Trampa a futuro | ✅ **Arreglado** (fase 4) |
| F1-C | Pico perdido subestima el drawdown | Sensor que miente | ✅ **Arreglado**, ventana ciega 1h (fase 3) |
| F1-B | Rebalanceo a medias | Ninguna: cierra | ✅ **Blindado con test** (fase 3) |

**Lo único que queda abierto es F1-A**, y por una razón estructural, no por falta
de tiempo: no se puede garantizar desde este lado que una orden en un exchange
ajeno y una fila en la base ocurran juntas. Se pasó de "invisible" a "se avisa al
arrancar", que es todo lo que se puede hacer sin un sistema de dos fases que este
bot no justifica.


---

## F5 · Lo que apareció al matar el proceso de verdad (10/09/2026)

**El `kill -9` en producción salió bien**, y además destapó algo que ningún test
simulado había mostrado.

### El resultado de la prueba

| | |
|---|---|
| **Recuperación** | **30,3 segundos** (systemd, `status=9/KILL` → reinicio) |
| Contabilidad | **Intacta**: 14 órdenes, efectivo $258,57, tenencias idénticas al último decimal |
| Pico | $1.088,90 antes y después: no retrocedió |
| El bot volvió a trabajar | Snapshot 826 → 827, decisión 49 → 50 |

Los 30 segundos son el `RestartSec` de systemd. Es un dato que no se podía
estimar: había que matarlo y mirar el reloj.

### 🟡 F5-A · Cada reinicio dispara una decisión extra

`run_trend_loop` arranca con `ultimo_dia = None`, así que al reiniciar el bot no
sabe que hoy ya decidió y decide de nuevo. Medido sobre el historial real:

| Día | Decisiones | Órdenes emitidas |
|---|---|---|
| 10/09 (dos deploys + el `kill -9`) | 4 | 0 |
| 07/08 | 8 | 0 |
| 02/09 | 3 | **2** |
| Otros 3 días con reinicio | 2 c/u | 0 |

**6 de 35 días** tuvieron decisión repetida. En 5 de esos 6 no se emitió ninguna
orden: el rebalanceo tiene banda muerta y el mínimo de $10, así que una cartera
cerca del objetivo no se toca.

**El 02/09 sí hubo 2 órdenes**, y no se puede saber si habrían salido igual sin
el reinicio. Queda como riesgo medido, no como pérdida confirmada.

**Por qué no se arregla acá**: la decisión en sí es idempotente —mira la MA200,
que no depende de cuántas veces se corra— y el riesgo real es que un reinicio
adelante un rebalanceo que iba a pasar igual al día siguiente. Arreglarlo
significa persistir el último día decidido y leerlo al arrancar, lo que **cambia
cuándo opera el bot** y por lo tanto exige re-verificar la paridad con cuidado.

No entra en el criterio "consecuencia en plata, hoy": con 30 reinicios en 54
días —lo que pasó en el carry— sí entraría. **Anotado para cuando se pase a
dinero real**, que es cuando el costo deja de ser hipotético.

### Lo que la prueba confirmó y no era obvio

El bot **sobrevive que lo maten sucio**, sin perder ni un centavo de la
contabilidad. Eso no es suerte: es el resultado directo de derivar todo el estado
de `trend_trades` en vez de guardarlo en memoria. La misma decisión que el carry
no había tomado, y que le costó mostrar +$3,86 cuando el real era +$0,03.

## Lo que este inventario NO cubre

- **El collector.** Se miró el camino que mueve plata; si el collector se cae,
  el candado de frescura ya frena al bot. Es un riesgo conocido y cubierto.
- **Corrupción de la base.** Si Postgres devuelve datos incorrectos en vez de
  fallar, nada de acá lo detecta.
- **Que la estrategia esté equivocada.** Un bot perfectamente resiliente puede
  seguir una estrategia que pierde. Contra eso está el replay, no esto.
