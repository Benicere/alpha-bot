# Dos instrumentos que medían mal — el guardia que echaba a todos y el número del arranque

**Severidad**: media (ninguno costó plata; los dos costaban decisiones)
**Detectado por**: usar la herramienta de verdad, y medir por hora en vez de una vez
**Fuente**: commits `24846a2`, `241eef4`, `docs/slos.md`

---

## Por qué van juntos

Los dos son **instrumentos que funcionaban mal sin fallar**. No se rompieron:
dieron una lectura equivocada con total normalidad, y por eso vivieron.

Uno rechazaba lo bueno; el otro informaba un número que no era el que importaba.
En los dos casos, **el instrumento parecía andar**.

## Qué pasó

### El paso 5 del deploy — el guardia que le pegaba a todo el mundo

El script de deploy tiene siete pasos. El quinto verifica que el código subido
**importe**, y se hace *antes* del restart — el único momento en que volver atrás
sale gratis.

Ese paso **nunca podía pasar**. El comando llevaba `print("imports OK")` dentro de
un `-c` entre comillas simples; PowerShell traduce `\"` a `"`, esas comillas
cierran el string en el shell remoto, y Python recibe un literal sin cerrar:
`SyntaxError`.

**Y el modo de falla es el que importa: fallaba sobre los deploys *sanos*.** No
dejaba pasar uno malo — no dejaba pasar ninguno.

> Un guardia que revisa a todos y no deja entrar a nadie termina despedido. Y ahí
> te quedaste sin guardia.

### La memoria de 400 MB que eran 63

Desde mayo, el proyecto citaba el consumo del bot en **356, 364, 397 o 414 MB**
según el documento. Todos esos números se midieron igual: **mirando el proceso
poco después de reiniciarlo.**

Con el instrumento nuevo tomando una medición por hora apareció esto:

| Cuánto hacía que arrancó | Memoria |
|---|---|
| Recién arrancado | 379 MB |
| Una hora después | 299 MB |
| Tres horas después | 298 MB |
| **Cuatro horas después** | **63 MB** |
| De ahí en adelante | 63 MB |

**Sin reiniciarse en el medio.** El sistema operativo le devuelve la memoria que
pidió para arrancar y no volvió a usar.

## Cuándo

| | Vivió |
|---|---|
| Paso 5 del deploy | 1 día (se introdujo y se detectó el 09-10/09/2026) |
| La memoria | **~4 meses** (desde mayo hasta el 10/09/2026) |

## Cómo se detectaron

**El paso 5: usándolo de verdad, contra el servidor de verdad.** Ningún test lo
habría visto, porque el error no estaba en el código sino **en el viaje del texto
entre tres programas** (PowerShell → shell remoto → Python).

**La memoria: midiendo por hora en vez de una vez.** No hubo ninguna
investigación — la instrumentación de los SLOs, puesta para otra cosa, mostró la
curva completa. El dato estuvo siempre disponible; lo que faltaba era mirarlo
cuatro horas después en vez de a los cinco minutos.

## Cuánto costó

**Paso 5: cero, y casi el guardia entero.** Se detectó el primer día. Pero el
costo real de no haberlo detectado no es un deploy roto: es que **el operador
aprende a saltear el chequeo**, y el día que tenga razón ya nadie lo escucha.

**Memoria: cero en plata, y decisiones tomadas con el número equivocado.** Sacar
pandas del bot vivo, reducir la whitelist a BTC+ETH e instalar el swap se
decidieron por un consumo de ~400 MB que era el pico de arranque.

**Ninguna de esas decisiones estuvo mal** —los 30 OOM del carry ocurrieron de
verdad y el pico es real, y lo que mata es el pico, no el promedio— pero el margen
siempre fue cinco veces más holgado de lo que la documentación decía.

## Por qué fue posible

**El paso 5**: nadie había corrido el script completo contra el servidor. Se
escribió, se revisó y se dio por bueno. El error vivía en una frontera que solo
existe en ejecución.

**La memoria**: el proyecto tenía escrita la lección correcta desde mayo, en
`docs/slos.md`:

> *"Nunca creer el primer número post-restart. Esperar 5-10 minutos."*

Esperar 5-10 minutos **no alcanzaba**: a los diez minutos el proceso todavía
marcaba ~380 MB. La regla estaba bien orientada y mal calibrada, y nadie la
volvió a mirar porque parecía resuelta.

## Qué lo arregló

**Paso 5** (`24846a2` y dos commits siguientes). Y acá hay algo que vale la pena
registrar: **el script falló tres veces en dos días, por tres razones distintas**, y
la segunda fue culpa del arreglo de la primera.

| Intento | Qué pasó |
|---|---|
| 1 | Las comillas del `print` rompían el comando remoto |
| 2 | Al arreglarlo, `tools/ops/` no se subía (nunca se había subido) |
| 3 | El glob `"$RAIZ/config/"*.yaml` — **mi arreglo** — hacía que PowerShell lo partiera en dos argumentos |

La forma correcta (`"$RAIZ/config/*.yaml"`, un solo argumento con barras normales)
anda desde las dos consolas. **Verificado el 11/09/2026: los tres siguen
arreglados.**

**Memoria** (`241eef4`): los números quedaron fechados como históricos, y se
agregó el dato sostenido en `docs/slos.md` con la curva completa.

## Qué lo previene

| | Mecanismo |
|---|---|
| Paso 5 | El deploy se corrió entero y salió OK en los 7 pasos. La verificación es usarlo |
| Memoria | El SLO-3 mide cada hora y queda registrado en `slo_samples`. No depende de que alguien se acuerde de mirar |

## Qué quedó sin resolver

**El script de deploy no tiene test.** Se verifica corriéndolo, y eso significa
que el próximo defecto de este tipo se va a descubrir igual que los tres
anteriores: en un deploy real.

Probarlo de verdad exigiría un servidor de prueba, que este proyecto no tiene y no
justifica. **Es una decisión consciente, no un olvido** — pero queda escrito que
el guardia se verifica usándolo.

---

## La lección, en una línea

> **Un chequeo que falla sobre lo bueno se desactiva solo**, porque el operador
> aprende a saltearlo. Es más peligroso que no tener chequeo, que al menos no da
> falsa seguridad.

Y la segunda, sobre medir:

> **El momento en que medís es parte de la medición.** Un número tomado a los
> cinco minutos de arrancar y uno tomado a las cuatro horas no son dos
> estimaciones del mismo valor: son dos valores distintos, y solo uno contesta la
> pregunta que importa.
