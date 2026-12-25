# web/ — Alpha Bot · Libro de correcciones

Una página que cuenta el proyecto por donde importa: **las seis veces que una
herramienta dijo una cosa y el bot hacía otra**, y qué quedó de cada número al
medirlo honestamente.

El gesto que organiza todo es el mismo del proyecto: **un número tachado y su
reemplazo.**

```
Profit factor declarado    1,75  →  0,85    Profit factor real
```

No tiene nada que ver con la operación del bot: **no lee la base de datos, no se
conecta al VPS, no toca nada**. Es un sitio estático. Podés borrar esta carpeta
entera y el bot sigue funcionando igual.

## Correrlo

```bash
cd web
npm install      # solo la primera vez
npm run dev      # http://localhost:3000
```

Hoy el 3000 lo usa `open-webui`, así que Vite termina en el 3001: mirá la dirección que
imprime. El puerto está pedido a propósito en `vite.config.js`: los 3010 / 3011 /
3012 son las cajas de Grafana del bot y no hay que pisarlas.

```bash
npm run build    # genera dist/
npm run preview  # sirve dist/ en el 3000
npm run hilo     # verifica que la historia no tenga capítulos sueltos
```

## Subirlo a Vercel

Sitio estático, sin backend ni variables de entorno:

```bash
npm i -g vercel
cd web
vercel            # producción: vercel --prod
```

Desde la web de Vercel: preset **Vite**, root directory `web`, build
`npm run build`, output `dist`.

## Las siete secciones

| | |
|---|---|
| **Portada** | El bot no funcionó. Lo que importa es cómo lo descubrí. |
| **01 · Libro de correcciones** | Las seis correcciones, en filas que se abren: qué asumía la herramienta, qué hacía el bot, y el efecto. |
| **02 · El terreno se hunde** | El mismo barrido medido siete veces mientras se arreglaban las herramientas. Datos reales de `sweep_results`. |
| **03 · Lo que murió** | Las mecánicas con su veredicto y su criterio firmado de antemano, incluida la que está en curso (el trader DeepSeek). |
| **04 · La ventana se cerró** | 600 operaciones en 2022-23, 50 en 2024-26. La hipótesis era correcta y llegó tarde. |
| **05 · La columna de la derecha** | Las dobles entradas: lo que se creía contra lo que quedó. |
| **06 · El expediente** | Las 6 eras y todos los capítulos, en orden y encadenados. |
| **07 · El balance** | Qué buscaba, qué encontró, qué quedó, qué costó. |

**Los conteos de los títulos salen de los datos** (mecánicas, dobles entradas,
capítulos): hasta el 02/11/2026 estaban escritos a mano y el de las dobles
entradas ya decía "trece" cuando eran doce.

Cualquier capítulo abre un lector a pantalla completa, y dentro de cada capítulo
se puede **bajar hasta la prueba**: el archivo, la corrida, la consulta o el
commit del que salió cada número.

## El sistema de diseño

Está tomado de **`referencia-estilo.html`**, guardado en esta misma carpeta. Es
papel de cuaderno de laboratorio: fondo crema, tinta cálida, y un único acento
óxido reservado para lo corregido.

| Rol | Valor |
|---|---|
| Papel | `#f4f1ea`, alternado con `#efebe1` |
| Tinta | `#17150f`, secundaria `#3d3830`, apagada `#8a8375` |
| Tachado | `#a8a294` con `line-through` de 3px |
| Óxido (lo corregido) | `oklch(0.52 0.13 25)` |
| Líneas | `#ddd8cb` |
| Panel oscuro | `#17150f`, para los gráficos |
| Display | **Newsreader**, peso 400 — lo que se lee |
| Datos y etiquetas | **JetBrains Mono** — lo que se mide |

Las reglas que hacen que se vea como un cuaderno y no como un sitio: los grupos
se separan con **líneas de 1px**, no con sombras ni bordes redondeados; los
rótulos de sección van numerados (`01 —`, `02 —`); y **el óxido nunca decora**,
solo marca lo que fue corregido.

## Cómo está armado

| Archivo | Qué tiene |
|---|---|
| `src/libro.js` | Las seis correcciones, las siete corridas del barrido, las mecánicas y su veredicto. |
| `src/contenido.js` | Las 6 eras y sus capítulos (33 al 11/11/2026), con sus párrafos, tablas, citas y datos. |
| `src/hilo.js` | Cómo se encadena la historia: de dónde viene cada capítulo y hacia dónde empuja. |
| `src/evidencia.js` | La prueba detrás de cada número, y las trece dobles entradas. |
| `src/App.jsx` | Las siete secciones y el lector. |
| `src/Bloques.jsx` | Renderiza cada tipo de bloque de contenido. |
| `src/Comparacion.jsx` | La doble entrada, con las barras a escala. |
| `src/useRuta.js` | Enrutado por hash: cada capítulo tiene su URL. |
| `src/styles.css` | El sistema de diseño completo. |

**Stack**: React 18 + Vite. Sin backend, sin 3D, sin librería de animación: la
página es papel, y el papel no se mueve.

### Las URLs

| URL | Qué abre |
|---|---|
| `#/` | la página completa |
| `#/cap/grietas/aria` | un capítulo |
| `#/ev/grietas/aria/aria-pf` | la evidencia detrás de un número |

## De dónde sale el contenido

De `docs/guia_alpha_bot.tex` —la guía que el autor lee— más `CLAUDE.md`,
`ROADMAP.md` (hoy `docs/ROADMAP.md`), `reports/experimentos/`, `Alternativas/`,
`patio_de_recreo/HALLAZGO.md` y el historial local de commits. Los números
del barrido salen de `sweep_results` en la base local (74.670 evaluaciones de
20.428 configuraciones únicas, 7 corridas, consultadas el 03/09/2026). Los del
paper trading, de la base del servidor: los del trend al 02/09 y al archivarlo
(02/11/2026), y los del trader DeepSeek la noche en que arrancó (02/11/2026).

**Cómo verificarlo después de tocar el contenido**: `npm run hilo` (que no queden
capítulos sueltos), `npm run build`, y mirarlo en un navegador a ancho de
escritorio y de celular. Las tablas son para datos cortos (números, en mono y
sin cortar línea): el texto largo va en listas, o la tabla se sale de la página.

**Ninguna cifra es una estimación.** Si actualizás el contenido, mantené esa
regla: cada número tiene que poder rastrearse a un archivo del repo o a una
consulta a la base. Y las analogías criollas del `.tex` (la cancha con lluvia, el
acoplado pinchado, el seguro del auto, el paraíso de pesca) están a propósito:
son el mecanismo por el que la guía es entendible, no adorno.
