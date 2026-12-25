# Dos veces el bot decidió con datos incompletos y no avisó

**Severidad**: alta (los dos con consecuencia en plata) · **Detectado por**:
ejecutar el inventario de fallas, no leerlo
**Fuente**: `reports/plan_resiliencia_20260910.md` (F1-E y F1-C)

---

## Por qué van juntos

Comparten causa: **el bot tomaba una decisión con información parcial y seguía
adelante como si estuviera completa.** En un caso faltaba un precio; en el otro,
un registro histórico. Los dos siguieron sin decir nada.

Separarlos escondería lo que tienen en común — y lo que tienen en común es lo
que hay que evitar la próxima vez.

## Qué pasó

### F1-E · Faltaba el precio de un símbolo y las órdenes salían al revés

`get_prices()` devolvía un diccionario y **los símbolos que fallaban simplemente
no entraban**. El ciclo solo cortaba si faltaban *todos*:

```python
if not precios:      # solo se protege del caso "no vino ninguno"
```

Con dos símbolos y uno fallando, el bot operaba igual. Medido con el código real
sobre una cartera de $2.200 (0,01 BTC + 0,5 ETH + $200 en efectivo):

| | Con los dos precios | Falta el de ETH |
|---|---|---|
| Equity | $2.200,00 | **$700,00** |
| Peso de ETH | 0,682 | **0,0** |
| Orden BTC | +$600,00 | **−$150,00** |
| Orden ETH | −$400,00 | **+$350,00** |

**No se equivocaba un poco: se equivocaba al revés.** Con la información correcta
vendía ETH y compraba BTC; sin el precio de ETH hacía exactamente lo contrario, y
**compraba más del activo que ya tenía** — porque `current_weights()` usa
`prices.get(s, 0.0)` y concluía que no lo tenía.

### F1-C · El freno del drawdown no frenaba

`peak_equity` se reconstruía desde `MAX(peak_equity)` de los snapshots, que es un
**acumulador**. Si el snapshot que llevaba el pico nuevo nunca se escribió —porque
el proceso murió antes— el pico volvía atrás.

Medido contra la base real: con un pico de **$2.799** y el proceso muerto antes de
guardarlo, tras reiniciar el bot recordaba **$2.000**.

| BTC | Equity | DD real | DD reportado | |
|---|---|---|---|---|
| 45.000 | $1.899 | 32,2% | 5,1% | |
| **40.000** | **$1.799** | **35,7%** | **10,1%** | **el freno no frena** |
| 35.000 | $1.699 | 39,3% | 15,0% | |

Uno de los criterios para pasar a dinero real es *"caída máxima < 35%"*. Con el
número reportado, **no se disparaba**.

## Cuándo

| | |
|---|---|
| Se introdujeron | desde el diseño original del trend (07/08/2026) |
| Se detectaron | 10/09/2026 |
| **Vivieron** | **~34 días**, todo el paper |

## Cómo se detectaron

**Ejecutando un inventario de fallas, no leyéndolo.**

La fase 1 del trabajo de resiliencia se propuso listar dónde podía romperse el
camino que mueve plata. La regla fue no escribir ningún ítem sin correrlo antes —
y eso cambió dos conclusiones:

- **F1-E resultó mucho peor de lo que sugería la lectura.** Leyendo el código
  parecía "el equity queda subvaluado". Ejecutándolo apareció que **las órdenes se
  invierten**.
- Otro ítem del inventario (morir a mitad de un rebalanceo) resultó **menos** grave:
  la contabilidad cerraba sola.

> Un inventario escrito leyendo código describe lo que uno *cree* que pasa. Este
> proyecto ya sabe cómo termina eso: el backtest que asumía el stop loss apagado
> se leía perfecto.

## Cuánto costó

**En plata realizada: cero, verificado.** Durante los 34 días del paper, el bot
emitió 14 órdenes y `get_prices()` nunca falló parcialmente — el SLO-4 registra
**0 errores de Binance**. La condición nunca se dio.

**Pero el costo potencial estaba medido**: sobre la cartera de ejemplo, dos
órdenes en la dirección equivocada son ~$750 mal asignados más los costos de ida y
de vuelta, porque el ciclo siguiente lo deshace.

**Y el de F1-C es peor que un costo**: un criterio de riesgo que no se dispara no
cuesta plata hasta el día que tendría que haber frenado algo.

## Por qué fue posible

**Ninguno de los dos estaba en una línea equivocada.** Cada función hacía algo
razonable por separado:

- `get_prices()` devolvía lo que consiguió. Razonable.
- `rebalance_orders()` calculaba sobre los datos que recibió. Razonable.
- `current_weights()` daba cero a un símbolo sin precio. Razonable.

**El error vivía en el supuesto que nadie escribió: que el diccionario viene
completo.** Es la sexta aparición del patrón del proyecto, pero en una forma
nueva — no es una herramienta desalineada del bot, es **el bot desalineado
consigo mismo entre dos funciones**.

Lo mismo en F1-C: guardar un acumulador es razonable; reconstruirlo desde él
también. Lo que falla es la combinación con un proceso que puede morir.

## Qué lo arregló

Verificado el 11/09/2026, **los dos siguen en el código**:

| | Arreglo | Dónde |
|---|---|---|
| F1-E | El ciclo exige el precio de **todos** los símbolos o no opera | `src/trend/loop.py:141` |
| F1-C | El pico se reconstruye también desde `MAX(equity)`, que es un hecho y no un acumulador | `src/trend/portfolio.py:70` |

**La decisión de diseño que salió de F1-E**: operar y registrar tienen criterios
distintos a propósito. El ciclo diario exige todos los precios; el snapshot
horario registra con los que haya y **avisa** que el número es parcial.

> Un snapshot que falta es un hueco en el historial de picos —lo que costó
> F1-C—. Un snapshot incompleto es un dato de menos. **Una orden equivocada es
> plata.**

## Qué lo previene

- **12 tests** en `tests/health/test_mundo_que_falla.py`. Verificados: **8 de 12
  fallan** si se revierten los arreglos.
- **7 E2E** en `tests/e2e/test_muerte_del_proceso.py` contra PostgreSQL real.
- El **replay** confirmó paridad 2378/2378 antes y después de los cambios.

## Qué quedó sin resolver

**La ventana ciega de F1-C es de una hora, y no se puede cerrar.** Si el pico
ocurrió *entre* dos snapshots y ninguna fila lo vio, no quedó registrado en
ningún lado. El bot toma un snapshot por hora.

Se pasó de *"se puede perder todo el historial de picos"* a *"se puede perder lo
que pasó en una hora"*. **Se acotó, no se eliminó** — y decirlo importa, porque un
arreglo del que se cree que cubre más de lo que cubre es peor que no tenerlo.

---

## La lección, en una línea

> **Un sistema que decide con datos parciales tiene que negarse a decidir, no
> completar los huecos con ceros.** Un cero no es "no sé": es un número, y los
> números se usan para calcular.
