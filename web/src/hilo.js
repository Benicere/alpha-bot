/**
 * El hilo narrativo.
 *
 * contenido.js tiene QUÉ pasó en cada capítulo. Este archivo tiene cómo se
 * encadenan: de dónde viene cada uno y hacia dónde empuja. Está separado a
 * propósito —una cosa, un lugar— para poder leer la continuidad de corrido y
 * detectar si algún capítulo quedó colgado sin conexión.
 *
 *   viene : la frase que retoma lo anterior. Se muestra ANTES del capítulo.
 *   lleva : el gancho a lo que sigue. Se muestra AL FINAL.
 *   refs  : capítulos que este menciona y a los que conviene poder saltar.
 *
 * El primer capítulo de la historia no tiene `viene`; el último no tiene `lleva`.
 */

export const HILO = {
  // ══════════════════════════════════════════════════ I — La fe ══
  apuesta: {
    lleva: "Con la tesis definida, faltaba lo más terrenal: decidir con qué monedas se opera. De doscientas candidatas tienen que quedar ocho.",
    sigue: "embudo",
  },
  embudo: {
    viene: "La tesis dice que el bot apuesta contra la multitud apalancada. Pero apostar contra la multitud requiere elegir primero en qué cancha jugar.",
    lleva: "Los filtros se armaron para dejar afuera lo manipulado. Cinco días después, una moneda que había pasado todos los filtros se derrumbó un 80% en un día.",
    sigue: "aria",
  },
  aria: {
    viene: "El embudo dejó ocho monedas que parecían de calidad. ARIA era, según el ranking, la mejor de todas: Profit Factor 3,89.",
    lleva: "ARIA obligó a construir el congelamiento de pares y a invertir la lógica del collector. Ese mismo día de cambios, una refactorización borró una línea y mató tres órganos del bot sin que nadie lo notara.",
    sigue: "zombie-nace",
    refs: ["threshold", "lluvia"],
  },
  "zombie-nace": {
    viene: "El 15 de abril fue el día de los grandes cambios post-ARIA: lista blanca manual, filtros nuevos, freno de emergencia recalibrado. Demasiadas manos en el código a la vez.",
    lleva: "El bug iba a sobrevivir 42 días sin que nadie lo notara. Mientras tanto, la vida del proyecto siguió: había que decidir qué hacer con las rachas de pérdidas que ya venían apareciendo.",
    sigue: "abril-decisiones",
    refs: ["zombie-muere"],
  },
  "abril-decisiones": {
    viene: "Con ARIA todavía fresco, la tentación de meterle frenos al bot era enorme. Tres ideas llegaron a la mesa y ninguna sobrevivió al contraste con los datos.",
    lleva: "Estas decisiones —no frenar tras perder, no cubrirse, aflojar el fusible— se tomaron con el mercado tranquilo. En mayo llegó la prueba de fuego.",
    sigue: "lluvia",
  },

  // ═════════════════════════════════════════════ II — Las grietas ══
  lluvia: {
    viene: "En abril se decidió, con datos, no frenar al bot después de una racha de pérdidas. El 13 de mayo el mercado puso esa decisión a prueba.",
    lleva: "La racha reabrió la pregunta que ya se había contestado en abril: ¿no convendría cortar antes? Esta vez se buscó la respuesta en seis años de historia.",
    sigue: "threshold",
    refs: ["aria", "abril-decisiones"],
  },
  threshold: {
    viene: "Cinco stops en CRV, cinco en AAVE, cuatro en DOGE. La intuición pedía a gritos congelar antes.",
    lleva: "Los datos defendieron al bot. Doce días después, una revisión de rutina descubrió que el bot venía operando con tres de sus cinco órganos muertos desde el 15 de abril.",
    sigue: "zombie-muere",
    refs: ["aria"],
  },
  "zombie-muere": {
    viene: "El bug nació el 15 de abril, cuando una refactorización borró una línea. Habían pasado 42 días y todo parecía normal.",
    lleva: "El zombie era un error de plomería. Al día siguiente apareció uno peor: el proceso que había elegido los parámetros del bot estaba haciendo trampa.",
    sigue: "lookahead",
    refs: ["zombie-nace"],
  },
  lookahead: {
    viene: "Descubierto el zombie, la desconfianza se extendió al resto del sistema. Si un componente vital podía estar muerto sin avisar, ¿qué más estaba mal?",
    lleva: "El número que justificaba la configuración en producción era falso. Y el experimento de 42 días que corría con esa configuración perdía plata. Había que decidir qué hacer con él.",
    sigue: "reset42",
  },
  reset42: {
    viene: "El backtest contra el que se comparaba el experimento estaba inflado por un sesgo recién descubierto. Comparar contra él no decía nada.",
    lleva: "Antes de dejar correr la configuración nueva, se auditó todo lo que no se había mirado. Aparecieron diecinueve hallazgos más.",
    sigue: "auditorias-mayo",
    refs: ["lookahead"],
  },
  "auditorias-mayo": {
    viene: "«No me quiero comer 42 días de nuevo en donde me entero que todo está mal.» Con esa instrucción arrancó la revisión.",
    lleva: "Con las comisiones ya corregidas se pudo hacer la prueba que faltaba: partir los seis años en dos mitades y ver si la estrategia era la misma en las dos épocas. No lo era.",
    sigue: "acoplado",
  },
  acoplado: {
    viene: "Las auditorías dejaron el backtest con las comisiones reales. Recién entonces tenía sentido preguntarle si la estrategia era estable en el tiempo.",
    lleva: "El bot arrancó con la configuración nueva, y con un tamaño de posición que un test de estrés había respaldado. Cuatro días después se descubrió que ese test también mentía.",
    sigue: "montecarlo",
  },
  montecarlo: {
    viene: "El tamaño de posición —tres posiciones simultáneas de hasta 30% cada una— se había elegido con un test de estrés que decía que la peor caída esperable era del 7,89%.",
    lleva: "Tres herramientas mentían: el backtest, el collector y el test de estrés. La orden fue corregirlas todas y recién después volver a preguntar si la estrategia servía.",
    sigue: "tres-bugs",
  },

  // ══════════════════════════════════════════ III — La demolición ══
  "tres-bugs": {
    viene: "En dos semanas se habían encontrado un componente muerto, un examen con las respuestas al lado y un test de estrés que subestimaba el riesgo. La pregunta ya no era si había más, sino cuántos.",
    lleva: "Con las tres fuentes de verdad corregidas, la pregunta de fondo volvía a estar abierta: ¿la estrategia tiene margen, sí o no? Se re-derivó todo desde cero.",
    sigue: "campania",
    refs: ["montecarlo", "lookahead"],
  },
  campania: {
    viene: "El stop loss dormido, el funding pronosticado y las operaciones fantasma habían inflado todos los números de referencia. Sin ellos, nadie sabía qué había realmente abajo.",
    lleva: "Con la tesis principal muerta quedaban ideas sobre la mesa. Antes de probarlas se estableció una regla que cambió cómo se decide todo lo que vino después.",
    sigue: "preregistro",
    refs: ["tres-bugs", "acoplado"],
  },
  preregistro: {
    viene: "La campaña dejó una tentación peligrosa: quedarse con el candidato menos malo. Se resistió, pero hacía falta una defensa sistemática contra esa tentación.",
    lleva: "Con la regla firmada, seis mecánicas entraron al banco de pruebas una atrás de la otra.",
    sigue: "seis-balas",
  },
  "seis-balas": {
    viene: "Cada experimento arrancó escribiendo qué resultado lo mataría, antes de tocar un dato. Ninguno pudo renegociar su criterio después.",
    lleva: "De seis quedó uno. Y del conjunto de cadáveres salió la única generalización que el proyecto se lleva a cualquier mercado.",
    sigue: "tesis-final",
    refs: ["campania"],
  },
  "tesis-final": {
    viene: "Seis mecánicas muertas y una viva. Con esa muestra ya se podía contestar la pregunta más general: ¿de dónde sale, en realidad, el rendimiento?",
    lleva: "El balance decía «un activo validado en el cajón». Un día después dejó de estar en el cajón.",
    sigue: "carry-cancha",
    refs: ["seis-balas"],
  },

  // ═════════════════════════════════════ IV — El sobreviviente ══
  "carry-cancha": {
    viene: "El único sobreviviente de los seis experimentos era el que no predice nada: cobra un peaje. Y el servidor ya estaba pago.",
    lleva: "Corrió 54 días sin que nadie tocara una tecla. El bot cumplió; el experimento, no.",
    sigue: "54-dias",
    refs: ["seis-balas", "tesis-final"],
  },
  "54-dias": {
    viene: "El backtest prometía entre 8 y 11% anual, cero años negativos en cinco mil simulados y una caída máxima del 1,46%. Faltaba ver si eso aparecía con el reloj corriendo hacia adelante.",
    lleva: "Antes de cerrar el capítulo quedaba una pregunta natural: ¿y si el problema es que el capital es chico?",
    sigue: "escalar",
    refs: ["carry-cancha"],
  },
  escalar: {
    viene: "El carry devolvió tres centavos en 54 días, y la causa fue que corrió con ocho monedas en vez de treinta y seis. Pero incluso arreglado eso, faltaba saber si el negocio escalaba.",
    lleva: "Con el carry sin medir y sin techo, la orden fue empezar de nuevo sin límites: probá lo que quieras y decime qué genera plata.",
    sigue: "patio",
  },

  // ══════════════════════════════════════════ V — Lo aburrido ══
  patio: {
    viene: "El carry converge a 8% anual y ahí se planta, que es lo mismo que paga un depósito sin infraestructura ni riesgo de ejecución. Hacía falta otra cosa.",
    lleva: "De nueve mecánicas quedó una, y es la más vieja y la menos glamorosa que existe.",
    sigue: "regla-vieja",
    refs: ["escalar"],
  },
  "regla-vieja": {
    viene: "Ochenta y cuatro corridas de nueve mecánicas distintas. Sobrevivió la que no predice nada y opera solo dos monedas.",
    lleva: "Quedaba una deuda pendiente: asegurarse de que el bot que iba a correr fuera exactamente la estrategia que se había aprobado. El carry había fallado justo en eso.",
    sigue: "replay",
  },
  replay: {
    viene: "El carry corrió 54 días una estrategia distinta a la validada y nadie se enteró hasta ver el resultado en cero. Esa lección tenía que convertirse en código.",
    lleva: "Con la paridad verificada, el bot arrancó el 7 de agosto. Y se quedó catorce días sin hacer absolutamente nada.",
    sigue: "senal",
    refs: ["54-dias"],
  },
  senal: {
    viene: "El replay confirmó que el bot es la estrategia validada. Al arrancar, Bitcoin y Ethereum estaban por debajo de su promedio de 200 días: señal apagada, todo en efectivo.",
    lleva: "El bot venía funcionando bien. Lo que no funcionaba era lo que contaba que estaba funcionando.",
    sigue: "dos-bugs",
    refs: ["replay"],
  },
  "dos-bugs": {
    viene: "Veintiséis días operando sin caerse, con el capital arriba y la exposición ajustándose sola. Una auditoría de rutina encontró que dos de las tres cosas que uno mira estaban rotas.",
    lleva: "Con los dos arreglos hechos y la paridad re-verificada, queda la pregunta que importa: después de todo esto, ¿dónde está parado el proyecto?",
    sigue: "hoy",
    refs: ["replay", "54-dias"],
  },
  hoy: {
    viene: "Cinco meses, seis estrategias muertas, seis veces el mismo error. Lo que queda corriendo es una regla de los años setenta sobre dos monedas.",
    lleva: "El bot siguió corriendo dos meses más sin que nadie lo tocara. En octubre llegó una caída, que es justo lo que el paracaídas prometía atajar.",
    sigue: "cierre-trend",
  },
  "cierre-trend": {
    viene: "El 2 de septiembre el bot iba cinco veces abajo de comprar y esperar, y la única pregunta que importaba era qué iba a hacer el día que el mercado se diera vuelta.",
    lleva: "Al archivarlo se revisaron los costos de todo el proyecto contra sus fuentes. Apareció uno solo equivocado, y era de esta estrategia.",
    sigue: "comision",
    refs: ["hoy", "regla-vieja"],
  },
  comision: {
    viene: "Ochenta y siete días de papel y un backtest de seis años, y en los dos la comisión era la misma. El problema era que no era la del mercado donde opera.",
    lleva: "Con el trend en su caja, el servidor quedó libre para otra pregunta: la de los que viven de tradear mirando el precio y las noticias.",
    sigue: "pregunta-llm",
    refs: ["replay", "54-dias"],
  },

  // ════════════════════════════════════════ VI — La otra pregunta ══
  "pregunta-llm": {
    viene: "Todo lo probado hasta acá eran reglas fijas, de las que se pueden simular seis años hacia atrás. La gente que vive de esto no opera así: mira el precio, lee el diario y decide.",
    lleva: "Una pregunta así se presta a mover el arco después. Antes de la primera decisión se escribió qué respuesta la mataría.",
    sigue: "criterio-llm",
    refs: ["lookahead", "preregistro"],
  },
  "criterio-llm": {
    viene: "Un modelo que decide todos los días produce cifras todos los días. Sin un criterio fijado antes, cualquier racha se puede leer como talento.",
    lleva: "Con el criterio corregido, la clave se cargó una noche de noviembre.",
    sigue: "primer-dia",
    refs: ["preregistro", "seis-balas"],
  },
  "primer-dia": {
    viene: "Las cuatro carteras tenían que arrancar el mismo día y con el mismo capital, o la comparación iba a medir cuándo entró cada una y no cómo decide.",
    lleva: "Ninguna de las cuatro podía ganar con una caída: lo mejor que podían hacer era salirse. Esa regla nadie la había discutido.",
    sigue: "cortos",
  },
  "cortos": {
    viene: "Que el modelo solo pudiera poner plata cuando creía que algo subía era la mitad de la herramienta, y la regla no salía de ningún dato.",
    refs: ["acoplado", "preregistro"],
  },
};

/** Devuelve {era, cap} para un id de capítulo. Sirve para los saltos cruzados. */
export function ubicar(eras, capId) {
  for (const e of eras) {
    const c = e.caps.find((x) => x.id === capId);
    if (c) return { era: e, cap: c };
  }
  return null;
}
