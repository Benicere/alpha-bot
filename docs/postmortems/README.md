# Post-mortems — el expediente de cómo falló este sistema

> **Fase 1 de 5.** Acá está el formato y el índice. Los post-mortems se escriben
> en las fases siguientes, uno por archivo o por grupo.
>
> Creado el 11/09/2026, cerrando la Fase 3.3 del ROADMAP (propuesta el 27/05).

## Para qué existe esta carpeta

Los incidentes de este proyecto **ya están todos documentados**: como casos de estudio
(antes en `CLAUDE.md`, desde el 03/12/2026 en esta carpeta), en `docs/ROADMAP.md` como entradas de historial, en la guía
como secciones narrativas. Nada de eso se pierde ni se reescribe.

Lo que falta es otra cosa: **leerlos juntos**. Ocho o diez incidentes contados
uno por uno, cada uno en su fecha y con su narrativa, no responden la pregunta
que importa de verdad:

> **¿Cómo se encuentran los errores en este sistema?**

Ningún caso de estudio la contesta solo. El conjunto quizás sí — y si no, eso
también hay que escribirlo.

## Las reglas de este formato

**1. No se reescribe la historia.** Un post-mortem reordena lo que ya se sabe.
Si un dato no quedó registrado en su momento, se escribe **"no quedó
registrado"** — que es información: dice qué no se estaba mirando entonces.

**2. Cada afirmación contra su fuente.** El commit, el código, la base, el
report. Si el incidente dice que algo se arregló, hay que encontrar el arreglo y
confirmar que sigue ahí. Este proyecto ya tuvo números falsos sobreviviendo meses
porque un documento los copió de otro.

**3. Cero culpa.** El formato es sobre el sistema. *"El test no existía"* es un
hallazgo; *"no se escribió el test"* es un reproche, y un reproche no cambia
ninguna decisión futura.

**4. Lo no verificable se marca.** Preferible un campo que diga "no se puede
saber" a uno que suene bien y sea inventado.

## El formato, y por qué cada campo

Un campo que no cambie una decisión futura sobra. Estos ocho la cambian:

| Campo | Para qué sirve, concretamente |
|---|---|
| **Qué pasó** | Una frase. Si no entra en una, el incidente son dos |
| **Cuándo** | Inicio, detección y **cuánto vivió**. La duración es el dato que duele |
| **Cómo se detectó** | **El campo más importante.** No "qué se rompió" sino qué lo hizo visible. Es el único que responde la pregunta de arriba |
| **Cuánto costó** | En plata, en tiempo o en decisiones tomadas con datos falsos. Un incidente sin costo medible es una anécdota |
| **Por qué fue posible** | La condición del sistema que lo permitió, no el error puntual. Un `NameError` se arregla en un minuto; que un `except` lo tragara es lo que costó 42 días |
| **Qué lo arregló** | Con el commit o el archivo. Verificable |
| **Qué lo previene** | El mecanismo que hace que no vuelva. Si la respuesta es "tener más cuidado", **no hay prevención** — y eso se escribe así |
| **Qué quedó sin resolver** | Lo que se decidió no arreglar, con la razón. Distinguir *arreglado* de *detectado* de *aceptado* |

## Los incidentes, ordenados por cuánto enseñan

No por gravedad ni por fecha: **por lo que deja cada uno**. El collector zombie
no es el que más plata costó —costó cero— pero es el que más enseña.

| # | Incidente | Cuánto vivió | Fuente | Fase |
|---|---|---|---|---|
| 1 | **El collector zombie**: 4 de 5 loops muertos, el proceso `active` | **42 días** | anexo del post-mortem (antes CLAUDE.md), .tex `sec:caso-collector-zombie` | 2 |
| 2 | **El funding predicho**: guardaba predicciones, no tasas liquidadas | **~2 meses** | CLAUDE.md (hoy `docs/ROADMAP.md` > Estados anteriores), ROADMAP 10/06 | 2 |
| 3 | **Las seis apariciones de "la herramienta asume ≠ el bot hace"** | 6 veces en ~5 meses | `docs/RULES.md`, Mandamiento 13 | 3 |
| 4 | **Las órdenes invertidas**: faltaba un precio y el bot operaba al revés | desde siempre hasta el 10/09 | reports/plan_resiliencia_20260910.md | 4 |
| 5 | **El pico de equity perdido**: el freno del drawdown no frenaba | desde siempre hasta el 10/09 | idem, F1-C | 4 |
| 6 | **El paso 5 del deploy**: fallaba sobre los deploys *sanos* | 1 día | commit `24846a2` | 4 |
| 7 | **La memoria de 400 MB que eran 63** | ~4 meses | docs/slos.md, commit `241eef4` | 4 |

**El #3 es un grupo, no un incidente.** Se escribe junto a propósito: seis casos
separados serían seis documentos diciendo lo mismo, y la pregunta que importa
—*por qué se repitió seis veces pese a que cada vez se prometió más cuidado*— solo
aparece al verlos en fila.

## Lo que este expediente NO va a cubrir

- **Los incidentes de mercado** (ARIA, la racha de CRV/AAVE). No son fallas del
  sistema: son el mercado haciendo lo suyo. Sus casos de estudio están en esta carpeta, con su texto original: `2026-04-14_colapso_de_aria.md` y `2026-05-13_crv_aave_lluvia_macro.md`.
- **Las estrategias que murieron.** Que el carry rindiera ~0% no es un incidente:
  es un experimento que dio negativo, que es el resultado más común y más sano.
- **Los errores de una sesión de trabajo.** Un test mal escrito que se corrige en
  la misma hora no deja lección; el ruido tapa la señal.

## Casos de estudio originales (movidos de `CLAUDE.md` el 03/12/2026)

Texto de época, sin reescribir y sin el formato de ocho campos. Son la fuente de varios
post-mortems de arriba.

| Archivo | Qué cuenta |
|---|---|
| [2026-04-14_colapso_de_aria.md](2026-04-14_colapso_de_aria.md) | ARIA cae −80% en un día; nace el freeze y la blacklist permanente |
| [2026-04-15_sweep_contaminado.md](2026-04-15_sweep_contaminado.md) | El sweep usaba pares manipulados; desde ahí solo `approved` |
| [2026-04-15_collector_zombie.md](2026-04-15_collector_zombie.md) (anexo) | El caso original del collector zombie |
| [2026-05-13_crv_aave_lluvia_macro.md](2026-05-13_crv_aave_lluvia_macro.md) | Racha de SL por el PPI: lluvia macro, no un par roto |
| [2026-05-28_auditorias_de_mayo.md](2026-05-28_auditorias_de_mayo.md) | Las cinco auditorías del 28-29/05 (matemática, código, memoria, seguridad) |
| [2026-05-28_reset_del_experimento_p15p75.md](2026-05-28_reset_del_experimento_p15p75.md) | Por qué y cómo se tiró el experimento P15/P97 |
