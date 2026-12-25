# SLOs — qué tiene que cumplir el bot para considerarse sano

> **Regla de esta página**: ningún número acá es lindo ni redondo por gusto. Cada
> uno sale de **un incidente que pasó** o de **una consecuencia medible**. Si un
> umbral no puede justificar de dónde salió, no es un SLO: es una superstición.

Medido el 09/09/2026 contra el VPS en producción (33 días de operación del trend), y
**re-verificado el 10/09** con la instrumentación ya funcionando — que es cuando los
números dejaron de ser estimaciones sobre el journal y pasaron a salir de `slo_samples`.

---

## Por qué esto va antes de instrumentar

Es fácil terminar con veinte métricas lindas que nadie mira. La pregunta no es
"qué puedo medir" sino "**qué me haría actuar si lo viera mal**". Una métrica que
no dispara ninguna decisión es ruido con formato de gráfico.

Los cuatro SLOs de abajo son los únicos que pasan ese filtro hoy.

---

## SLO-1 · El bot decide todos los días

| | |
|---|---|
| **Objetivo** | Una decisión cada 24h. Alerta si pasan **más de 26h** sin ninguna |
| **Medido el 09/09** | 47 decisiones, peor intervalo **24h 16s**. Cero huecos |
| **Al 10/09** | 51 decisiones. Ojo: 4 de ellas el mismo día, por reinicios (F5-A) |
| **De dónde sale el umbral** | El margen de 2h cubre una demora del ciclo o un reinicio, sin tolerar un día perdido |

**Por qué importa, con número**: el backtest muestra que **un día de demora en
ejecutar se come un cuarto del resultado anual**. No es una molestia operativa: es
la diferencia entre 20% y 15% en el año.

**Qué pasa si se viola**: el bot está vivo pero no decide — el escenario más
difícil de detectar, porque `systemctl` dice `active` y Telegram no avisa nada.
Es el collector zombie con otro disfraz.

> Ya existe implementado como `check_trend_deciding` en `tools/ops/healthcheck.py`.
> Este documento le pone el número y la justificación que le faltaban.

**Desde el 02/11/2026 (trader DeepSeek)**: mismo umbral y mismo motivo —una decisión
por día—, medido **por cartera de DeepSeek**: cada una tiene que tener una decisión
*buena* en las últimas 26h (`check_llm_deciding`; el panel del tablero 3010 lee
`llm_decisiones`). Dos matices escritos en el código: mientras no hay clave el
chequeo da OK ("esperando la clave": esperar no es una falla), y "comprar y esperar"
no cuenta porque decide una sola vez en su vida. Para que el umbral siga siendo
honesto, la primera decisión también espera a las 16:30 de Nueva York: si arrancara
al mediodía, la segunda llegaría 29h después y el SLO saltaría sin que pase nada.

---

## SLO-2 · Los datos que alimentan la señal llegan frescos

| | |
|---|---|
| **Objetivo** | Una vela nueva por hora. Alerta si pasan **más de 3 horas** |
| **Medido el 09/09** | Promedio 60,3 min · **peor caso real 115,6 min (1,93h)** |
| **De dónde sale el umbral** | 3h deja 1 hora de margen sobre el peor caso observado |

**⚠️ Hallazgo del 09/09/2026**: el umbral que usa hoy `healthcheck.py` para
`candles` es de **2 horas**, y el peor gap real medido fue de **1,93 horas**. Está
a cuatro minutos de disparar una falsa alarma.

Eso no es un detalle: **una alerta que salta sin que pase nada entrena a
ignorarla**, y el día que salte de verdad nadie va a mirar. Se sube a 3h.

**Por qué importa**: `candles` es de donde sale la señal del trend. Si se atrasa,
el bot decide con precios viejos — y si se atrasa más de 3 días, el candado de
`TrendExecutor.MAX_STALENESS_DAYS` directamente lo frena.

**El incidente que lo justifica**: el collector zombie estuvo **42 días** con las
velas congeladas. Este SLO lo habría cazado en 3 horas.

**Desde el 02/11/2026**: el trader DeepSeek no lee `candles` para decidir —le pide
los precios directo a Binance (cripto) y a Yahoo Finance (ETFs), y si falta uno no
decide—. El SLO-2 sigue igual porque sigue midiendo lo que importa de él: que el
collector esté vivo, que es justo lo que el zombie escondió. Si se reactiva el trend,
vuelve a ser además la fuente de su señal.

---

## SLO-3 · La memoria no lleva al bot a que lo maten

| | |
|---|---|
| **Objetivo** | Alerta si el proceso pasa de **600 MB** de RSS sostenido |
| **Medido el 09/09** | 355,7 MB · pico 431,6 MB (estimado desde el journal) |
| **Medido el 10/09** | **62,7 MB sostenido**, con la instrumentación ya andando |
| **De dónde sale el umbral** | 600 MB deja ~360 MB para PostgreSQL y el sistema. Por encima, el OOM killer empieza a mirar al bot |

**El incidente que lo justifica**: **30 muertes del proceso en 54 días** durante
el carry, varias confirmadas como OOM killer, con la máquina en 861 de 961 MB.

**Estado actual**: el problema no se está dando (29 días sin un solo OOM antes de
instalar el swap, y desde el 09/09 hay 2 GB de swap como red). El SLO existe para
enterarse **antes** de que vuelva, no después.

**Lo que mostró la instrumentación el 10/09, y no se sabía**: el proceso arranca
en ~300-380 MB y **el sistema le va devolviendo memoria hasta estabilizar en unos
63 MB**, sin reiniciarse. Verificado contra tres fuentes que coinciden
(`/proc/PID/statm`, `VmRSS` y `MemoryCurrent` de systemd), sobre un proceso con
siete horas de vida.

O sea que **el número que este proyecto venía citando —356 MB, 364 MB, 414 MB—
era siempre el del arranque**, medido a los minutos de reiniciar. El consumo
sostenido real es cinco veces menor.

Eso no relaja el umbral de 600 MB: los OOM del carry ocurrieron igual, y el pico
de arranque sigue siendo real. Pero cambia el margen: el bot está mucho más lejos
del techo de lo que la documentación decía.

*Es la misma lección de mayo escrita en este archivo —"nunca creer el primer
número post-restart"— pero al revés: durante meses se creyó el número del
arranque porque nadie miró siete horas después.*

**Qué pasa si se viola**: el bot se cae, systemd lo levanta, y el operador no se
entera salvo que mire el journal. Con el trend no se pierde estado —la
contabilidad se reconstruye desde `trend_trades`— pero es goteo silencioso.

---

## SLO-4 · Binance responde

| | |
|---|---|
| **Objetivo** | Menos del **5% de llamadas fallidas** en una ventana de 24h |
| **Medido el 09/09** | **0 errores en 7 días** (211 líneas de log) |
| **Medido el 10/09** | **0 errores en 30 llamadas**, latencia media **0,27 s** |
| **De dónde sale el umbral** | Con ~50 llamadas diarias, 5% son 2-3 fallas: tolera un hipo de red, no una caída sostenida |

**Honestidad sobre este número**: es el **único de los cuatro que no está
calibrado contra un incidente propio**, porque no hubo ninguno. Es un umbral de
arranque, y hay que ajustarlo cuando existan datos de cómo falla Binance de
verdad. Se deja anotado para no olvidarlo.

**Por qué importa igual**: hoy el bot no sabe distinguir "Binance está lento" de
"Binance está caído". Las dos se ven igual desde afuera: el ciclo no ejecuta.

**Desde el 02/11/2026**: el trader DeepSeek también cuenta sus llamadas a Binance en
este SLO (los precios de BTC y ETH). Las de **Yahoo Finance** (los ETFs) **no** se
cuentan a propósito: es otra fuente, y mezclarlas haría que una caída de Yahoo
pareciera una de Binance. Yahoo a veces le contesta 429 a las IPs de datacenter; el
trader reintenta, reusa una misma respuesta durante un minuto para pedir menos, y si
igual falta un precio no decide ese ciclo. No tiene SLO propio todavía: no hay datos
de cómo falla, y un umbral sin incidente que lo justifique sería otra superstición.

---

## Lo que deliberadamente NO se mide

Tan importante como la lista de arriba:

| Qué | Por qué no |
|---|---|
| Latencia de cada llamada individual | El bot decide **una vez por día**. Que una llamada tarde 200 ms o 2 s no cambia una sola decisión |
| Uso de CPU | Nunca fue un problema: el bot duerme el 99,9% del tiempo |
| Métricas de las estrategias apagadas | El carry y la de funding no corren. Medirlas es ruido |
| Rendimiento (equity, PnL, drawdown) | **Ya está en Grafana** y no es un SLO: un mal mes no es una falla del sistema, es la estrategia haciendo lo suyo. Confundir las dos cosas lleva a "arreglar" una estrategia que funciona |

Ese último punto es el que más fácil se confunde. **Un SLO mide si el bot hace lo
que dice hacer, no si gana plata.** Un bot que decide todos los días, con datos
frescos y sin caerse, está sano aunque el mercado esté en contra.

---

## Cuándo esto NO alcanza

Estos cuatro SLOs cubren **que el bot funcione**. No cubren:

- **Que la estrategia sirva.** Para eso hacen falta ~4,7 años de datos (Sharpe
  1,18), y ningún panel lo va a acelerar.
- **Que los datos sean correctos**, solo que sean frescos. Una vela fresca con el
  precio equivocado pasa los cuatro SLOs. Contra eso está el
  `check_funding_matches_official` del healthcheck, que compara contra la fuente
  oficial — el candado que se puso después del bug del funding predicho.
- **Errores lógicos.** Si mañana alguien cambia la MA de 200 a 20 días, todos los
  SLOs siguen en verde. Contra eso está `trend_replay.py` y el Mandamiento 13.

*Es el tablero del auto: te dice que el motor anda, que hay nafta y que la
temperatura está bien. No te dice si estás yendo para el lado correcto.*
