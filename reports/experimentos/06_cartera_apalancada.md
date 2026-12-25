# EXP-06 — Cartera 6: ¿sabe DeepSeek cuándo apostar fuerte?

> **Pre-registrado el 16/11/2026, ANTES de la primera decisión de la cartera 6.**
> Pedido del autor: una cartera casi igual a la 5 con una diferencia que él ve
> como bisagra: "aplicar mecánicas de apalancamiento para ver cómo se comporta".
> Y que, si hace falta vigilar el precio segundo a segundo, se haga sin gastar la
> API de DeepSeek. Los criterios de abajo no se renegocian después.
>
> **Arranque**: la primera vuelta de las 16:30 de Nueva York después del deploy.
> **Veredicto**: a los 180 días de su primera decisión (si arranca el 16/11/2026,
> el 15/05/2027).
>
> **Firma del autor**: pendiente.

## La pregunta

La cartera 5 puede comprar o vender en corto, pero nunca exponerse a más que su
capital. La 6 puede exponerse **hasta 3 veces su capital**, pagando interés por
lo prestado y con el riesgo de que la liquiden.

> **¿La 5 con permiso para apalancarse decide mejor que la 5? Y cuando se
> apalanca fuerte, ¿acierta más que cuando no?**

La segunda mitad es la que importa. Apalancarse no cambia en qué dirección
apuesta DeepSeek, solo el tamaño de la apuesta. Si el apalancamiento sirve, es
porque DeepSeek **sabe cuándo sabe**: se pone fuerte los días en que tiene
razón. Si se pone fuerte al azar, el apalancamiento solo agranda el ruido y le
suma el costo del préstamo.

## Lo que ya se sabía antes de empezar (y el prior honesto)

- **El apalancamiento multiplica lo que hay, sea lo que sea.** Con ventaja, la
  agranda. Sin ventaja, agranda las pérdidas y suma un costo fijo: 8% anual sobre
  lo prestado. Con 3x son 2 capitales prestados, o sea **16% anual del capital
  solo en intereses**. Para empatar a la 5 tiene que ganarle eso.
- **El desgaste por volatilidad.** Un día −10% y al otro +11,1%: sin
  apalancamiento quedás igual; con 2x, −2,2%. Con cripto, que se mueve fuerte,
  pesa aunque DeepSeek acierte la dirección de largo plazo.
- **La liquidación es irreversible.** Una mala racha con 3x puede cerrar todo en
  el peor momento, y lo que viene después ya no se recupera con esa plata.
- **El antecedente del proyecto**: la estrategia de funding operaba futuros con
  apalancamiento y no tenía ventaja (PF 0,85 en el re-sweep honesto del 11/06).
  El trend se diseñó en spot justamente "para que no exista la liquidación".

**Prior**: lo más probable es que la 6 termine **peor que la 5**, porque lo más
probable es que DeepSeek no tenga ventaja (EXP-04: el 51% de López-Lira) y el
interés se cobra igual. Vale la pena igual: cuesta ~$0,02 por día de DeepSeek y
responde una pregunta que las otras cinco no pueden responder.

## Diseño

**Es la cartera 5 con una sola diferencia.** Mismo modelo, mismos siete activos,
misma hora, mismo internet, mismos límites por decisión, mismos costos y misma
ejecución (cripto enseguida, ETFs en la apertura). Lo distinto:

| | Cartera 5 | Cartera 6 |
|---|---|---|
| Peso por activo | -1 a 1 | **-3 a 3** |
| Suma en valor absoluto | hasta 1 | **hasta 3** |
| Plata prestada | no hay | **lo expuesto por encima del capital** |
| Interés | no | **8% anual**, cobrado hora por hora |
| Liquidación | no se modela | **capital < 25% de lo expuesto → se cierra todo** |

Los parámetros viven en `src/llm_trader/core.py` (`APALANCAMIENTO_MAXIMO`,
`MARGEN_MANTENIMIENTO`, `TASA_PRESTAMO_ANUAL`), no en un YAML: cambiar uno es
correr otro experimento (ARCHITECTURE.md E3).

**De dónde sale cada número:**

- **3x**: el máximo de una cuenta con margen cruzado de Binance.
- **25%**: el mantenimiento mínimo de Reg T (EE.UU.) para posiciones compradas.
  Con 3x, alcanza con que la cartera entera se mueva **11% en contra** para que
  la liquiden; con 2x, 33%; con 1x, 100%.
- **8% anual**: en el medio del rango real de fines de 2026 (5-6% del margen de
  un broker de ETFs, 5-12% del préstamo en USDT o del funding de un perpetuo).
  Fijo a propósito: atarlo a una tasa de mercado sumaba otra fuente que se puede
  caer.

**La deuda** es todo lo expuesto por encima del capital. Un corto ocupa capital
igual que una compra (la regla de la 5): 100% comprado y 100% corto sobre $1.000
son $2.000 expuestos y $1.000 prestados, aunque la venta en corto haya dejado
efectivo positivo.

**El vigía** (`src/llm_trader/vigia.py`): una liquidación no espera a la vuelta
de 15 minutos del bot. El vigía mira el precio todo el tiempo:

- cripto por el WebSocket público de Binance, **un precio por segundo**;
- ETFs, los cinco en un pedido a Yahoo, **cada minuto con la bolsa abierta**, y
  despierta justo después de la apertura por si hay un salto.

Calcula el margen en memoria y solo escribe en la base si hay que liquidar.
**No usa la API de DeepSeek**: DeepSeek decide una vez por día, igual que las
demás. Si el WebSocket se cae, reconecta solo, y mientras tanto el loop de 15
minutos revisa lo mismo con los precios de siempre.

**La liquidación** cierra al precio de ese momento lo que se puede cerrar
(cripto siempre, ETFs solo con la bolsa abierta). Lo demás sale a cero en la
apertura siguiente. La cartera queda en efectivo hasta su próxima decisión, y al
día siguiente DeepSeek ve "TE LIQUIDARON el dd/mm". Queda anotada como una fila
de `llm_decisiones` con estado `liquidacion`, y sus órdenes atadas a esa fila.

**Con el margen debajo del mínimo no se agranda nada** (agregado el 16/11/2026,
antes de la primera decisión, tras el code review): un broker no deja abrir
posiciones a una cuenta que está para liquidar. Achicar o cerrar se permite
siempre.

**Las cinco carteras que ya corren no se tocan.** Lo que reciben la 1, la 2 y la
5 quedó idéntico hasta la última coma: `tests/test_llm_apalancado.py` lo ata con
una huella tomada antes de agregar la 6.

**Arranca sola y cuenta sus propios días**, igual que la 5.

### Simplificaciones (anotadas para no olvidarlas)

- **3x en ETFs pide "portfolio margin"**: una cuenta común de EE.UU. (Reg T) da 2x
  de un día para otro. La 6 opera con una sola regla de 3x para todo.
- **Una sola cuenta para cripto y ETFs** (margen cruzado). En la vida real son
  dos cuentas en dos lugares distintos.
- **No se cobra el préstamo del activo en corto** (igual que en la 5), solo el
  interés de la plata prestada.
- **La liquidación no tiene multa.** Binance cobra una comisión de liquidación;
  acá se cierra con el costo normal por lado.
- **Se liquida todo, no lo justo.** Un broker real suele cerrar lo necesario para
  volver al mínimo. Cerrar todo es la versión más dura, y la más fácil de leer.
- **Si el vigía está ciego** (bot caído, WebSocket y Yahoo caídos a la vez), la
  liquidación llega tarde, con un precio peor. Si el capital llega a cero, la
  cartera queda **quebrada**: no se le pregunta más a DeepSeek.
- **La orden de cripto sale antes que la de ETFs** (misma fricción que en las
  demás carteras). Si una decisión necesita achicar un ETF para agrandar cripto,
  la cripto se recorta hasta el tope de 3x y la diferencia espera la decisión
  siguiente.

## Qué se mide, y qué cuenta como resultado

### 1. Plomería — las dos primeras semanas

- Decide todos los días (mismo SLO-1 de 26 h que las otras).
- Cuando se apalanca, el efectivo queda negativo, la exposición pasa de 100% en
  el tablero, y `llm_intereses` suma una fila por hora.
- El vigía loguea cada hora cuántos precios recibió y el peor margen que vio.

### 2. El criterio principal, a los 180 días

Se compara **contra la cartera 5, en el mismo período**: desde el primer
snapshot de la 6. Tres cosas:

- **Diferencia de rendimiento**: la 6 menos la 5, en puntos porcentuales.
- **Aciertos cuando se apalanca fuerte**: de las predicciones de la 6 con peso
  distinto de cero, qué parte se movió para el lado que apostó (comprado y subió,
  o corto y bajó), **separando los días en que estaba expuesta más de 1,5 veces**
  (suma de los pesos en valor absoluto de esa decisión) de los demás. Sale de
  `llm_predicciones` unida a `llm_decisiones`.
- **Días apalancada**: cuántas decisiones tuvieron exposición mayor a 1,5x.

| Veredicto | Condición (todas juntas) |
|---|---|
| **SABE CUÁNDO APOSTAR** | la 6 le gana a la 5 por **10 puntos o más** **y** sus aciertos con más de 1,5x son **55% o más**, con **al menos 100** predicciones resueltas en esos días, **y** más altos que sus aciertos con 1,5x o menos |
| **EL APALANCAMIENTO RESTA** | la 6 pierde contra la 5 por **10 puntos o más** **y** sus aciertos con más de 1,5x son **menos del 50%** |
| **CASI NO SE APALANCA** | menos de **30 decisiones** con exposición mayor a 1,5x en 180 días: pudiendo, casi no lo usó |
| **SIN RESPUESTA** | cualquier otra cosa |

**Por qué 10 puntos y no 5 como en EXP-05**: el apalancamiento agranda la
varianza. Con 3x, una diferencia de 5 puntos es más fácil de sacar por suerte
que en la 5.

**Las liquidaciones se informan aparte y no deciden el veredicto.** Una sola
puede ser mala suerte de un día; lo que se juzga es si apostar fuerte acierta.

**Lo honesto sobre estos umbrales**: medio año de capital es casi ruido, y con
3x el ruido es el triple. Lo más probable es **SIN RESPUESTA** o **EL
APALANCAMIENTO RESTA**. Las dos son información.

**Ninguna cartera pasa a dinero real por este experimento**, salga como salga.

## Qué corta el experimento antes de tiempo

- Lo mismo que EXP-04 y EXP-05: cambia el modelo, o el gasto se sostiene sobre
  el tope.
- **Se toca la consigna de la 6 sin tocar la de la 5** (fuera de la regla del
  apalancamiento y la línea del margen): deja de comparar "con apalancamiento
  contra sin" y pasa a comparar redacciones. El contador vuelve a cero.
- **Queda quebrada** (capital ≤ 0): el experimento termina ahí, con veredicto
  **EL APALANCAMIENTO RESTA** si los aciertos con más de 1,5x fueron menos de
  50%, y **SIN RESPUESTA** si no.

## Qué NO dice este experimento, salga como salga

- No dice si apalancarse sirve en general: dice qué pasa con **este** modelo,
  **esta** consigna, **estos** siete activos y **estos** seis meses.
- No dice cuánto costaría de verdad (dos cuentas, portfolio margin, multa de
  liquidación, préstamo de los cortos).
- No cambia los veredictos de EXP-04 ni de EXP-05.

## Dónde mirar

- Tablero `localhost:3010`, pestaña **"6 · Apalancada"**: margen ahora,
  liquidaciones e intereses, el indicador "Cuando se apalancó fuerte, ¿acertó la
  dirección?", el gráfico "6 contra 5" y cuántas veces está expuesta hora por hora.
- Telegram: cada liquidación avisa en el momento.
- Logs del VPS: `Vigía:` una línea por hora con el peor margen que vio.
