# EXP-05 — Cartera 5: ¿poder vender en corto hace mejor a DeepSeek?

> **Pre-registrado el 11/11/2026, ANTES de la primera decisión de la cartera 5.**
> Pedido del autor: "que el bot, con la información que maneja la IA, tome las
> mejores decisiones; que solo ponga capital cuando piensa que sube me parece
> incompleto". Los criterios de abajo no se renegocian después.
>
> **Arranque previsto**: 11/11/2026 a las 16:30 de Nueva York (18:30 en Argentina).
> **Veredicto**: 10/05/2027, a los 180 días.

## La pregunta

Las carteras de EXP-04 solo pueden estar compradas o en efectivo. Si DeepSeek lee
que algo va a caer, lo mejor que puede hacer es salirse y no ganar nada. La
cartera 5 puede, además, **vender en corto**: ganar si el activo baja.

> **¿La cartera 1 con permiso para vender en corto decide mejor que la cartera 1?**

## Lo que ya se sabía antes de empezar (y el prior honesto)

- **Poder cortar solo suma si hay ventaja.** Con ventaja, cortar es usar la otra
  mitad de lo que se sabe. Sin ventaja, resta: casi todos estos activos tienden a
  subir con los años (BTC, ETH, SPY, QQQ, GLD), así que un corto hecho al azar
  pierde en promedio lo mismo que una compra hecha al azar gana.
- **La pérdida de un corto no tiene techo.** Una compra pierde como mucho lo que
  se puso; un corto, si el activo se dispara, pierde más que eso.
- **El antecedente del propio proyecto**: en la estrategia de funding, el lado
  SHORT fue el que no tenía ventaja estable, y sacarlo mejoró los resultados
  (04/06/2026). Otra mecánica: no prueba nada acá, pero dice que cortar bien es
  más difícil que comprar bien.

**Prior**: lo más probable es que los cortos no sumen, porque lo más probable es
que DeepSeek no tenga ventaja (el 51% de López-Lira; ver EXP-04). Vale la pena
igual: cuesta ~$0,02 por día y responde la pregunta del autor con datos.

## Diseño

**Es la cartera 1 con una sola diferencia.** Mismo modelo, mismos siete activos,
misma hora, mismo internet (búsqueda y lectura), mismos límites por decisión,
mismos costos y misma ejecución (cripto enseguida, ETFs en la apertura). Lo
único distinto:

- **Un peso puede ir de -1 a 1.** Negativo = vendido en corto.
- **La suma de los pesos en valor absoluto no puede pasar de 1.** Un corto de
  30% ocupa tanto capital como una compra de 30%. Sin eso, 100% comprado + 100%
  corto sumaría "cero" y sería apalancamiento x2.
- La consigna le explica las dos caras del corto ("ganás si baja, perdés si
  sube, y esa pérdida no tiene techo") y que cortar no es obligatorio.

**Las cuatro carteras de EXP-04 no se tocan.** Lo que reciben la 1 y la 2 quedó
idéntico hasta la última coma, y `tests/test_llm_cortos.py` lo ata con una huella:
si cambia, el test falla. El contador de EXP-04 sigue corriendo desde el 02/11.

**Arranca sola y cuenta sus propios días**: su día 1 es su primera decisión. No
hay fotos de su capital antes de esa decisión.

### Simplificaciones (anotadas para no olvidarlas)

- **No se cobra el costo de mantener el corto.** En la vida real, cortar un ETF
  cuesta un interés por el préstamo (en SPY, QQQ, GLD o TLT, del orden de 0,3-1%
  anual) y cortar cripto se hace con perpetuos, que cobran o pagan funding cada 8 h
  (históricamente el corto **cobra** en promedio). Las dos cosas se compensan en
  parte; ninguna está en la cuenta.
- **Abrir o cerrar un corto cuesta lo mismo que comprar o vender** (0,12% por lado
  en cripto, 0,05% en ETFs). En futuros de Binance la comisión es menor.
- **No hay llamadas de margen.** Con la exposición bruta limitada al 100%, un
  corto solo se fuerza a cerrar si el activo más que se duplica; no se modela.
- **En la vida real hace falta otra cuenta**: cortar cripto al contado no se
  puede (hace falta futuros) y cortar ETFs pide una cuenta con margen. Esta
  cartera no dice nada de esa operatoria.

## Qué se mide, y qué cuenta como resultado

### 1. Plomería — las dos primeras semanas

- Decide todos los días (mismo SLO-1 de 26 h que las otras).
- Cuando corta, la orden sale (cantidad negativa en `llm_trades`) y el capital
  se mueve en contra cuando el activo sube.

### 2. El criterio principal, a los 180 días (10/05/2027)

Se compara **contra la cartera 1, en el mismo período**: desde el primer snapshot
de la 5. Las dos cosas que se miran:

- **Diferencia de rendimiento**: la 5 menos la 1, en puntos porcentuales.
- **Aciertos de sus cortos**: de las predicciones de la 5 con peso negativo
  (estaba corta), qué parte de las veces el activo cerró más abajo al día
  siguiente. Sale de `llm_predicciones` (`peso < 0`, `subio = false`).

| Veredicto | Condición (todas juntas) |
|---|---|
| **LOS CORTOS SUMAN** | la 5 le gana a la 1 por **5 puntos o más** **y** sus cortos aciertan **55% o más** con **al menos 100** días-corto resueltos |
| **LOS CORTOS RESTAN** | la 5 pierde contra la 1 por **5 puntos o más** **y** sus cortos aciertan **menos del 50%** |
| **CASI NO CORTA** | menos de 100 días-corto resueltos en 180 días: el modelo, pudiendo, casi no usó la herramienta |
| **SIN RESPUESTA** | cualquier otra cosa |

**Lo honesto sobre estos umbrales**: medio año de capital es casi ruido (el trend
necesitaba ~4,7 años para decir algo). Por eso el veredicto pide que la plata y
los aciertos digan lo mismo: una diferencia de capital sin cortos que acierten
es suerte del mercado, no de los cortos. Lo más probable es **SIN RESPUESTA**, y
eso también es información: los cortos no hicieron una diferencia grande.

**Ninguna cartera pasa a dinero real por este experimento**, salga como salga.

## Qué corta el experimento antes de tiempo

- Lo mismo que EXP-04: cambia el modelo, o el gasto se sostiene sobre el tope.
- **Se toca la consigna de la 5 sin tocar la de la 1** (fuera de la regla de los
  cortos): deja de comparar "con cortos contra sin cortos" y pasa a comparar
  redacciones. Se cambia el contador a cero.

## Qué NO dice este experimento, salga como salga

- No dice si cortar sirve en general: dice qué pasa con **este** modelo, **esta**
  consigna y **estos** siete activos, en **estos** seis meses.
- No dice cuánto costaría cortar de verdad (préstamo, funding, cuenta de margen).
- No cambia el veredicto de EXP-04: su criterio sigue siendo el de la cartera 1.

## Dónde mirar

- Tablero `localhost:3010`, sección "5 · DeepSeek con internet y cortos": el
  gráfico "5 contra 1, desde el día en que arrancó la 5" y el indicador "Cuando
  estuvo corta, ¿bajó al día siguiente?".
- Estado: `.venv/bin/python -m tools.ops.status` en el VPS.
