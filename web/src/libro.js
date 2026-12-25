/**
 * El libro de correcciones.
 *
 * Las seis veces que una herramienta asumió una cosa y el bot hizo otra. No
 * fueron bugs en el sentido clásico: en los seis casos alguien tomó lo que
 * estaba a mano y tenía el nombre parecido.
 *
 * Todo sale del repositorio y de la base local. Las corridas del barrido se
 * consultaron el 03/09/2026 sobre `sweep_results`, que acumula 74.670
 * evaluaciones de 20.428 configuraciones únicas en 7 corridas.
 */

export const CORRECCIONES = [
  {
    n: "01",
    fecha: "10 jun",
    titulo: "El stop loss dormía ocho horas",
    asumia: "que la pérdida se podía aguantar hasta pasado el período mínimo",
    hacia: "lo ejecutaba desde el primer segundo, como cualquier bot real",
    efecto: "37% → 18%",
    efectoEt: "aciertos",
    detalle:
      "El simulador salteaba todas las velas del período mínimo de permanencia antes de chequear el stop: una línea de código estaba escrita antes de otra. Dejaba «aguantar» operaciones que en la realidad se cortaban con pérdida, lo que inflaba todas las ganadoras. Es como evaluar a un conductor en un simulador donde el cinturón recién se abrocha a los diez minutos: los choques tempranos no contaban.",
    firma: "Todos los números de referencia del proyecto pasaron a ser un techo optimista, no una expectativa.",
    cap: "tres-bugs",
  },
  {
    n: "02",
    fecha: "10 jun",
    titulo: "Se guardaba el pronóstico, no el hecho",
    asumia: "que el valor de funding en la base era la tasa cobrada",
    hacia: "leía la estimación que se congela ocho horas antes del cobro",
    efecto: "0 de 96.910",
    efectoEt: "coincidencias",
    detalle:
      "Binance publica, durante las ocho horas previas a cada cobro, una estimación que cambia minuto a minuto. Recién al cierre la tasa queda liquidada. El recolector anotaba la estimación más vieja y nunca la corregía. Verificado contra la API oficial: ni un solo valor guardado coincidía con el real. El bot decidía con el pronóstico del partido mientras el backtest usaba el resultado final.",
    firma: "1.031 valores corregidos y 96.910 insertados desde la fuente oficial antes de volver a medir nada.",
    cap: "tres-bugs",
  },
  {
    n: "03",
    fecha: "10 jun",
    titulo: "El test de estrés sorteaba operaciones imposibles",
    asumia: "que las pérdidas llegan de a una y en orden aleatorio",
    hacia: "abre hasta tres posiciones a la vez, y las malas vienen en racha",
    efecto: "7,89% → 13,9%",
    efectoEt: "peor caída",
    detalle:
      "Sorteaba operaciones sueltas y las aplicaba de a una, así que era ciego a dos cosas que importan mucho: que las pérdidas vienen agrupadas y que el bot tiene hasta el 90% del capital expuesto simultáneamente. Subestimaba el riesgo por partida doble. Y era el número con el que se había decidido cuánto arriesgar por operación: la herramienta que existía para medir el riesgo era la que lo escondía.",
    firma: "La tabla que fijó el tamaño de posición se había calculado además con operaciones que el bot, en modo solo-largo, nunca haría.",
    cap: "montecarlo",
  },
  {
    n: "04",
    fecha: "6 ago",
    titulo: "El carry corrió con ocho monedas",
    asumia: "que el bot elegía entre las 36 aprobadas, como el experimento que lo validó",
    hacia: "elegía entre 8, heredadas de la estrategia muerta",
    efecto: "7,95% → 4,92%",
    efectoEt: "anual simulado",
    detalle:
      "Una línea: whitelist() donde debía decir approved(). Nadie escribió un bug — el módulo nuevo tomó la lista que estaba a mano, armada con criterios de reversión a la media que no tienen nada que ver con cobrar peaje. Cincuenta y cuatro días de experimento midieron una versión mutilada, y devolvieron tres centavos. Es el equipo que ganó el torneo con el plantel completo y sale a la cancha con ocho suplentes.",
    firma: "Regla que quedó: cuando una estrategia pasa del backtest al bot, verificar que el universo de datos sea el mismo, no solo que la lógica lo sea.",
    cap: "54-dias",
  },
  {
    n: "05",
    fecha: "2 sep",
    titulo: "El resumen leía un registro vacío",
    asumia: "que el último registro guardado traía la decisión del bot",
    hacia: "la guardaba una vez por día y dejaba vacíos los otros 23",
    efecto: "607 de 644",
    efectoEt: "filas en blanco",
    detalle:
      "El mensaje que llega los domingos por Telegram decía «COMPRADO en ?». El bot sabía perfectamente en qué estaba comprado; el mensaje no. Con 23 de cada 24 registros vacíos, la probabilidad de que el mensaje saliera bien era 1 en 24. Lo mismo pasaba en el panel principal del tablero: las dos únicas superficies que se miran.",
    firma: "Arreglado, desplegado, y las 607 filas viejas reparadas con un script versionado que reconstruye desde la tabla de decisiones.",
    cap: "dos-bugs",
  },
  {
    n: "06",
    fecha: "2 sep",
    titulo: "La llave estaba al revés",
    asumia: "que había que habilitar futuros y bloquear el mercado al contado",
    hacia: "compra al contado: con esa clave no habría podido operar",
    efecto: "spot / futuros",
    efectoEt: "invertido",
    detalle:
      "Era la instrucción correcta para el bot de funding, que murió en junio. La estrategia que corre hoy compra spot. Seguir la guía al pie de la letra producía una clave incapaz de ejecutar la única estrategia viva, y el descubrimiento habría ocurrido con dinero real sobre la mesa. La instrucción se quedó describiendo un bot que ya no existe.",
    firma: "Sexta aparición del mismo patrón, esta vez en la documentación y no en el código.",
    cap: "dos-bugs",
  },
];

/**
 * El paisaje de parámetros, corrida por corrida.
 *
 * Cada barrido evalúa miles de configuraciones. Lo que mide esta tabla es qué
 * fracción del paisaje quedaba por encima del break-even (rendimiento 1,0) y
 * por encima del piso que el proyecto exigía (1,3). A medida que se corrigen
 * las herramientas, el terreno se hunde — hasta quedar, en promedio, bajo el
 * agua.
 *
 * Consultado el 03/09/2026 sobre sweep_results de la base local.
 */
export const PAISAJE = [
  { fecha: "15 abr", n: 4500, medio: 1.201, sobre1: 84.7, sobre13: 20.1,
    nota: "Con look-ahead: los umbrales se calculaban viendo el futuro" },
  { fecha: "28 may", n: 8820, medio: 1.174, sobre1: 82.4, sobre13: 21.2,
    nota: "Validación estricta, sin ver lo que venía" },
  { fecha: "2 jun", n: 11340, medio: 1.123, sobre1: 70.9, sobre13: 16.3,
    nota: "Corte temporal: la estrategia medida por épocas" },
  { fecha: "3 jun", n: 22680, medio: 1.129, sobre1: 68.0, sobre13: 18.0,
    nota: "Barrido ampliado sobre los dos períodos" },
  { fecha: "4 jun", n: 1024, medio: 1.931, sobre1: 100.0, sobre13: 97.9,
    nota: "Solo-largo. Parecía una meseta dorada: el 98% superaba el piso",
    destacar: "meseta" },
  { fecha: "10 jun", n: 8770, medio: 1.082, sobre1: 53.6, sobre13: 14.5,
    nota: "Con las tres fuentes de verdad ya corregidas" },
  { fecha: "11 jun", n: 17536, medio: 0.944, sobre1: 22.8, sobre13: 1.9,
    nota: "Honesto. El terreno promedio quedó bajo el break-even",
    destacar: "hundido" },
];

export const PAISAJE_META = {
  filas: 74670,
  unicas: 20428,
  corridas: 7,
  operaciones: 189672484,
};

/** Las mecánicas probadas y su veredicto. */
export const MECANICAS = [
  { n: "Funding rate", f: "abr – jun", d: "Apostar contra la multitud apalancada cuando el desbalance llega a un extremo.", v: "Muerta · rendimiento 0,85", cap: "campania" },
  { n: "Percentil por par", f: "11 jun", d: "Medir a cada moneda contra su propia historia en vez de un conjunto global.", v: "Muerta · la zona óptima salta", cap: "seis-balas" },
  { n: "Funding + interés abierto", f: "12 jun", d: "Exigir que además del extremo haya apalancados nuevos amontonándose.", v: "Muerta · la hipótesis era correcta", cap: "seis-balas" },
  { n: "Arbitraje entre exchanges", f: "12 jun", d: "Cobrar el diferencial de funding entre Binance y Bybit.", v: "Muerta · −0,15% anual", cap: "seis-balas" },
  { n: "Base spot-futuro", f: "12 jun", d: "Cobrar la diferencia entre el precio al contado y el del futuro.", v: "Muerta · contra criterio firmado", cap: "seis-balas" },
  { n: "Cascadas de liquidación", f: "12 jun", d: "Seguir el momentum que dejan las liquidaciones forzadas.", v: "Muerta · 1,8 operaciones al mes", cap: "seis-balas" },
  { n: "Carry delta-neutral", f: "jun – ago", d: "Comprar al contado, vender el futuro del mismo activo, cobrar el peaje cada ocho horas.", v: "Sin medir · corrió mutilada", cap: "54-dias" },
  { n: "Momentum", f: "6 ago", d: "Comprar lo que viene subiendo, en monedas medianas.", v: "Muerta · y no escalaba", cap: "escalar" },
  { n: "Seguir la tendencia", f: "7 ago – 2 nov", d: "Sobre la media de 200 días, comprado. Abajo, en efectivo. Sin apalancamiento.", v: "Viva · archivada el 2 nov", viva: true, cap: "regla-vieja" },
  { n: "Un modelo que lee noticias", f: "desde 2 nov", d: "DeepSeek decide una vez por día con precio y noticias, contra tres carteras de control.", v: "En curso · veredicto el 1 may 2027", cap: "criterio-llm" },
];

/** La ventana que se cerró: por qué murió la tesis. */
export const VENTANA = {
  antes: { et: "2022 – 2023", v: "600", pie: "operaciones que la señal encontraba" },
  despues: { et: "2024 – 2026", v: "50", pie: "las que quedaban al llegar" },
  caida: "−92%",
};
