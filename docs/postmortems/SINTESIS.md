# Qué enseña el conjunto que no enseñaba ningún incidente por separado

> **Fase 5 de 5**, el entregable del expediente. Once incidentes, cada uno
> documentado en su archivo; acá se leen juntos por primera vez.
>
> 11/09/2026.

---

## La tabla que había que hacer

Para cada incidente: **¿qué lo hizo visible?**

| # | Incidente | Cómo se detectó | Categoría |
|---|---|---|---|
| 1 | Collector zombie | El log decía "cerró limpio" y la tabla tenía datos frescos. **Contradicción** entre dos fuentes | Comparar dos fuentes |
| 2 | Funding predicho | Auditoría que comparó la base contra la API oficial | Comparar dos fuentes |
| 3 | SL apagado en `min_hold` | Auditoría leyendo el backtest línea por línea | Lectura dirigida |
| 4 | SHORTs fantasma | La misma auditoría, revisando qué pool alimentaba el Monte Carlo | Lectura dirigida |
| 5 | Carry con 8 pares | **54 días de resultado en cero** obligaron a preguntar por qué | Resultado absurdo |
| 6 | Vol targeting que se cancelaba | 1,5×, 2× y 3× daban todos ~8,5%. **Demasiado prolijo** | Sospecha metodológica |
| 7 | MA de 280 días | Revisando la ventana al mezclar calendarios | Lectura dirigida |
| 8 | Órdenes invertidas (F1-E) | **Ejecutar** el inventario de fallas en vez de leerlo | Ejecutar lo que se supone |
| 9 | Freno del drawdown (F1-C) | Idem | Ejecutar lo que se supone |
| 10 | Paso 5 del deploy | Usar el script de verdad, contra el servidor de verdad | Ejecutar lo que se supone |
| 11 | Memoria 400 MB → 63 MB | Medir por hora en vez de una vez | Medir en el momento correcto |

## El recuento

| Categoría | Casos |
|---|---|
| Lectura dirigida (auditoría con hipótesis) | **3** |
| Ejecutar lo que se supone que funciona | **3** |
| Comparar dos fuentes | **2** |
| Resultado absurdo | **1** |
| Sospecha metodológica | **1** |
| Medir en el momento correcto | **1** |
| **Un test automático** | **0** |

## Lo primero, que es lo que más incomoda

> **Ningún test encontró ninguno de los once.**

Y no es que el proyecto no tuviera tests: tenía 151 en mayo, 254 en agosto, 398
hoy. Los tests **previenen regresiones** —eso lo hacen bien y está verificado— pero
**no descubren** este tipo de error.

La razón es estructural: un test verifica que el código haga lo que el autor
esperaba. **Los once incidentes son casos donde lo que el autor esperaba era el
error.** Un test escrito con el mismo supuesto equivocado pasa en verde.

## ¿Hay un patrón, o son once causas distintas?

**Hay un patrón, y es más chico de lo que parece.** No es "seis categorías":
cinco de las seis son variantes de una sola cosa.

> **Los once se encontraron poniendo el sistema frente a algo externo a él.**

| Contra qué se contrastó | Casos |
|---|---|
| Otra fuente de datos (la API oficial, otra tabla) | 1, 2 |
| El comportamiento real, ejecutando | 8, 9, 10 |
| Una hipótesis explícita ("¿y si el SL está apagado?") | 3, 4, 7 |
| El resultado esperado (cero no tiene sentido) | 5, 6 |
| Otro momento en el tiempo | 11 |

**La excepción interesante es el #6** (el vol targeting). Es el único que no se
contrastó contra nada externo: se cazó desconfiando de **la forma** del resultado.
Que tres apalancamientos distintos dieran el mismo número no es imposible — es
sospechosamente limpio.

Un caso de once no es un patrón. **Es una anécdota valiosa**, y se registra como
tal.

## El método, escrito para reusar

Si tuviera que buscar errores en un sistema nuevo, en este orden:

1. **Ejecutá lo que asumís que funciona.** Tres de once salieron de acá, y es lo
   más barato. Un inventario de fallas escrito leyendo código describe lo que uno
   *cree*; ejecutándolo, dos de los ítems cambiaron de conclusión.
2. **Comparalo contra una fuente externa.** No contra otra parte del mismo
   sistema: contra el exchange, contra el proveedor, contra el reloj.
3. **Buscá contradicciones entre dos cosas que deberían coincidir.** El collector
   zombie apareció así, sin que nadie lo buscara.
4. **Desconfiá de los resultados demasiado limpios** tanto como de los absurdos.
5. **Medí más de una vez, en momentos distintos.** El #11 estuvo disponible cuatro
   meses; faltaba mirarlo a las cuatro horas en vez de a los cinco minutos.

## La categoría que no estaba en el plan: prevención mal calibrada

Al escribir los once apareció algo que no era una de las categorías previstas:
**tres casos donde la prevención existía y medía mal.**

| Qué había | Qué pasaba |
|---|---|
| *"Nunca creer el primer número post-restart, esperar 5-10 minutos"* (mayo) | A los 10 minutos marcaba 380 MB. El sostenido son 63 |
| Umbral de velas en 2h | El peor caso real era 1,93h: **a 4 minutos de la falsa alarma** |
| El paso 5 del deploy | Fallaba sobre los deploys **sanos** |

**Esto es peor que no tener prevención**, y la razón es psicológica antes que
técnica: un mecanismo mal calibrado **da la tranquilidad de estar cubierto sin
estarlo**, y encima enseña a ignorar sus propias alertas.

*Es el matafuegos que alguien colgó, nadie probó, y todos miran de reojo pensando
"por lo menos hay uno".*

**La conclusión práctica**: los mecanismos de prevención también hay que
verificarlos, y contra datos reales. Los tres se descubrieron cuando alguien
comparó el umbral con lo que efectivamente pasaba.

## Las acciones preventivas prometidas: qué se cumplió

`CLAUDE.md` dejó cinco acciones tras el collector zombie (27/05/2026).
**Verificadas una por una el 11/09/2026:**

| # | Qué se prometió | Estado |
|---|---|---|
| 1 | Healthcheck de frescura con alerta por Telegram | ✅ `tools/ops/healthcheck.py` |
| 2 | Auditar los `try/except` para que loguen | ✅ salvo **uno a propósito**: `metricas.py` |
| 3 | E2E que verifiquen que el collector escribe | ✅ 6 tests en `test_collector_escribe.py` |
| 4 | `tools/ops/status.py` consolidado | ✅ existe, 17 funciones |
| 5 | Documentar invariantes implícitos (el orden de tasks) | ⚠️ **a medias** |

**Cuatro de cinco cumplidas.** Es mejor de lo que suele pasar con las listas de
acciones preventivas, y vale registrarlo.

**La excepción de la #2 es deliberada y conviene no "arreglarla"**:
`src/utils/metricas.py:118` se traga la excepción al leer `/proc/self/statm` y
devuelve `None`. Es el único lugar del proyecto donde tragar es correcto — medir
nunca puede romper lo medido — y está escrito en el docstring del módulo. En
cualquier otro lado es la bomba que costó 42 días con el collector zombie.

**La quinta quedó a medias, y de la peor forma**: el invariante del orden de tasks
del collector está explicado en `CLAUDE.md`, pero **no en el código**. Quien
refactorice `src/collector/main.py` no va a leer `CLAUDE.md` primero.

Es exactamente el problema que la acción quería resolver.

## Cuándo este método NO sirve

- **No encuentra errores de criterio.** Si la estrategia está equivocada, los
  once métodos de arriba la van a confirmar como correctamente implementada.
- **No reemplaza los tests: los complementa.** Los tests impiden que un error
  arreglado vuelva. Eso está verificado **en un solo caso**: de los 12 tests que
  dejó el incidente de los datos incompletos, se revirtieron los arreglos y
  **8 fallaron**. Para los otros diez incidentes cada arreglo tiene su test, pero
  nadie comprobó que efectivamente falle sin el arreglo.
- **Depende de que alguien mire.** Salvo el #11, los diez restantes necesitaron
  una persona con una hipótesis. Eso no escala con el tamaño del sistema.
- **Once casos son pocos.** Este documento describe cómo se encontraron errores en
  *este* proyecto. Que sirva en otro es una hipótesis, no un resultado.

---

## Lo que el conjunto enseña y ningún caso enseñaba solo

**Tres cosas:**

1. **Los tests no descubren; protegen.** Cero de once. Quien mida la salud de un
   proyecto por su cobertura está midiendo la resistencia a regresiones, no la
   probabilidad de tener un error escondido hoy.

2. **"Tener más cuidado" falló cuatro veces seguidas.** Después de la #3 se
   prometió cuidado y vino la #4; después de la #4, vinieron la #5 y la #6. No fue
   falta de voluntad: es que la intención depende de que alguien se acuerde en el
   momento correcto. **El mecanismo no.**

3. **La prevención también se verifica.** Tres mecanismos existían y medían mal.
   Un chequeo que nadie contrastó contra la realidad es una hipótesis con cara de
   garantía.
