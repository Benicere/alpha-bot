# grafana/llm — el tablero del 3010 (trader DeepSeek)

Lo provisiona la caja `grafana-llm` de `docker-compose.yml` (esta carpeta se monta en
`/etc/grafana/provisioning`). La base es la del VPS por el túnel (`datasources/postgres.yml`).

## Está en el formato de pestañas (desde el 14/11/2026)

`dashboards/llm.json` NO es el JSON clásico de Grafana (`"panels": [...]`). Es el formato
nuevo, **v2beta1** ("dynamic dashboards"), el único que tiene pestañas. Tiene dos mitades:

- **`spec.elements`**: la definición de cada panel (`panel-7`, `panel-42`...): título,
  consultas (`data.spec.queries[].spec.query.spec.rawSql`) y visualización (`vizConfig`).
- **`spec.layout`**: un `TabsLayout`; cada pestaña tiene una grilla de 24 columnas con
  `GridLayoutItem`s que apuntan a un elemento por nombre y le dan `x`, `y`, `width`, `height`.

**Un panel definido en `elements` que no está en ninguna pestaña no se ve, y Grafana no
avisa.** `tests/health/test_tablero_llm_estructura.py` exige que cada panel esté en
exactamente una pestaña.

Para agregar un panel: copiá un elemento parecido con un nombre nuevo (`panel-47`) y sumale
un `GridLayoutItem` en la pestaña que corresponda. La `y` es relativa a esa pestaña.

**Cada cartera tiene un color fijo** en los gráficos de líneas: 1 violeta, 2 azul, 3 verde,
4 naranja, 5 rojo, 6 amarillo (override `byName` con `mode: fixed`). Si una serie no lo tiene,
Grafana le da uno de su paleta y puede repetir el de otra (le pasó a la 6 con el violeta de la 1).
Al copiar un gráfico, revisá que sus overrides nombren las series que ese gráfico muestra.
`test_cada_cartera_tiene_su_color_en_todos_los_graficos` lo controla.

Los nombres de las pestañas van **sin tildes ni eñes**: Grafana arma la dirección de cada
una con el nombre (`/d/llm-main?dtab=salud`) y se come esas letras ("Órdenes" daba
`dtab=rdenes`). Hay un test que lo controla.

## El tablero "Precios" (desde el 21/11/2026)

`dashboards/precios.json` (`/d/precios`, link arriba del tablero de las carteras) muestra el
precio y las velas de cualquier símbolo de Yahoo Finance. **No es parte del experimento** y
no usa la base: lee la API de gráficos de Yahoo (la misma de `src/llm_trader/mercado.py`)
con el plugin **Infinity**, que la caja instala con versión fija
(`GF_PLUGINS_PREINSTALL` en `docker-compose.yml`, en segundo plano: con la instalación
sincrónica, sin internet y con el volumen vacío, Grafana no arranca). La fuente es
`datasources/yahoo.yml`.

- Está en el formato clásico (`"panels": [...]`), no en v2beta1: no tiene pestañas y así
  los tests de `llm.json` no lo tocan.
- **Un solo pedido a Yahoo para los cuadros de arriba**: lo hace "Precio ahora" y los otros
  lo reusan con la fuente `-- Dashboard --`. Con un pedido por cuadro, el refresco de 30 s
  serían diez por minuto, y Yahoo corta con 429.
- Las respuestas de Yahoo vienen en listas paralelas (horas por un lado, precios por otro);
  las arma en filas una expresión JSONata en `root_selector`.
- El símbolo va en la dirección con `${simbolo:percentencode}`, y la fuente solo puede
  pedirle a `query1.finance.yahoo.com` (`allowedHosts`). `tests/health/test_tablero_precios.py`
  controla las dos cosas.
- **Los menús** son variables de Infinity con datos fijos (`source: inline`) y JSONata:
  *Activo* sale del catálogo según el *Tipo* (el catálogo está dentro del JSON; cada
  símbolo se verificó contra Yahoo el 21/11/2026, y el Merval no está porque Yahoo no da
  su historia). *Vela usada* (oculta) se recalcula con cada cambio de rango: los límites
  de Yahoo (1 minuto: último mes; 5-30 minutos: 60 días; 1 hora: 2 años) y como mucho
  3000 velas; si la elegida no alcanza, la automática.
- **Tres trampas de las expresiones**, las tres probadas: (1) Infinity solo arma filas
  nuevas si la expresión entera va entre paréntesis; (2) Grafana reemplaza `$tipo` por la
  variable `tipo` aunque esté dentro del JSONata, así que las variables internas no pueden
  llamarse como las del tablero; (3) en 12.4.2 `:json` no pone comillas y `:doublequote`
  no protege las de adentro, así que las variables entran como
  `$decodeUrlComponent("${x:percentencode}")`. El test controla (2) y (3).

## Cómo se carga un cambio

Grafana lee el archivo al arrancar. Después de editarlo:

```
docker compose restart grafana-llm
```

(En las pruebas del 14/11 no lo releyó solo aunque el archivo cambiara; no confiar en eso.)

Antes de commitear: `pytest tests/health/test_tablero_llm_estructura.py` y
`pytest -m e2e tests/e2e/test_tablero_llm.py` (corre cada consulta contra una base de verdad).

## La versión de Grafana está fija (12.4.2), a propósito

El formato v2beta1 todavía puede cambiar entre versiones. Con `latest`, una actualización
podía dejar el tablero roto sin aviso. Para subir de versión, probarla antes en un Grafana
descartable con este mismo tablero, en otro puerto:

```
docker run -d --name gf_prueba -p 3099:3000 -e GF_SECURITY_ADMIN_PASSWORD=prueba \
  -e GF_FEATURE_TOGGLES_ENABLE=dashboardNewLayouts -e GRAFANA_PG_PASSWORD=<la del .env> \
  --add-host host.docker.internal:host-gateway \
  -v "<copia de grafana/llm>:/etc/grafana/provisioning" grafana/grafana-oss:<versión nueva>
```

y recorrer las diez pestañas mirando que aparezcan todos los paneles, sin errores. Si
anda, cambiar la versión en `docker-compose.yml` (el test exige que sea un número fijo).

## Cosas que se ven raras y no son problemas

- En los logs de Grafana aparece, cada vez que carga el tablero, un error
  `[SHOULD NOT HAPPEN] failed to update managedFields ... field not declared in schema`.
  Es un defecto de Grafana 12.4.2 con cualquier tablero v2: sale igual con un tablero
  mínimo creado por su propia API. No afecta lo que se ve.
- `GF_FEATURE_TOGGLES_ENABLE=dashboardNewLayouts`: en 12.4.2 ya viene prendida. Se deja
  escrita para que la dependencia se vea.

## Cómo se hizo la conversión (por si hay que repetirla)

No se escribió a mano: el tablero clásico se cargó en un Grafana 12.4.2 descartable, se
le pidió a Grafana su versión v2beta1 (`/apis/dashboard.grafana.app/v2beta1/...`), y las
filas se pasaron a pestañas con un script. Después se compararon los 38 paneles uno por
uno contra el original (títulos, consultas, descripciones, opciones): las únicas
diferencias fueron una lista vacía de `mappings` que Grafana descarta y un `value: null`
en el umbral base de una tabla, las dos sin efecto.
