/**
 * NIVEL 4 — donde el zoom deja de mostrar relato y empieza a mostrar prueba.
 *
 * Cada entrada es un número que aparece en la historia, con de dónde salió:
 * el archivo, la corrida, la consulta o el commit. La regla del proyecto es que
 * ninguna cifra sea una estimación; esto es lo que hace verificable esa regla.
 *
 * Y varias entradas tienen DOS columnas: el número que se creía y el número que
 * quedó al medirlo honestamente. Esa diferencia es, en buena medida, de qué se
 * trató el proyecto entero.
 */

export const EVIDENCIA = {
  /* ─────────────────────────────── el margen que no existía ─────────── */
  "pf-p12": {
    dato: "Profit Factor 0,85",
    cap: "campania",
    doble: {
      titulo: "La configuración que operaba el bot",
      antes: { et: "Lo que se creía", v: "1,75", pie: "Barrido del 04/06, con el stop dormido las primeras 8 h y el funding pronosticado" },
      despues: { et: "Medido honesto", v: "0,85", pie: "Barrido del 11/06 con las tres fuentes de verdad corregidas" },
      lectura: "Por cada $100 que gana en operaciones buenas, pierde $118 en las malas. El número viejo no era una exageración: era el resultado de sumar tres defectos que se tapaban entre sí.",
    },
    fuentes: [
      { k: "Corrida", v: "8.768 configuraciones × 3 direcciones × 3 períodos" },
      { k: "Expediente", v: "reports/sweep_summary.md, entrada 10–11/06" },
      { k: "Commit", v: "«Campania 10-11/06 cerrada: SIN edge operable»" },
      { k: "Decisión", v: "no se efectivizó ninguna configuración" },
    ],
  },

  "win-rate": {
    dato: "Aciertos: 18–20%",
    cap: "tres-bugs",
    doble: {
      titulo: "Porcentaje de operaciones ganadoras",
      antes: { et: "Lo que se creía", v: "37%", pie: "Con el simulador que ignoraba el stop las primeras 8 horas" },
      despues: { et: "Medido honesto", v: "18–20%", pie: "Con el stop activo desde el minuto cero, igual que el bot vivo" },
      lectura: "El simulador dejaba «aguantar» las operaciones que en la realidad se cortaban con pérdida. Eso no bajaba un poco el número: lo partía casi al medio, y de ahí salía todo lo demás.",
    },
    fuentes: [
      { k: "Causa", v: "un `continue` escrito antes del chequeo del stop, no después" },
      { k: "Archivo", v: "src/backtest/engine.py" },
      { k: "Commit", v: "«Fix GRAVE: el backtest desactivaba el SL durante min_hold»" },
      { k: "Alcance", v: "todos los números de referencia del proyecto" },
    ],
  },

  "lookahead-pf": {
    dato: "PF 1,65 → 1,48",
    cap: "lookahead",
    doble: {
      titulo: "El barrido que eligió los parámetros",
      antes: { et: "Con el futuro a la vista", v: "1,65", pie: "Percentiles calculados sobre los seis años completos" },
      despues: { et: "Solo con el pasado", v: "1,48", pie: "Percentiles recalculados dentro de cada tramo, sin ver lo que venía" },
      lectura: "Una caída de exactamente ese orden es lo esperable al quitar ese sesgo. Que fuera coherente con la teoría es lo que permitió confiar en el número nuevo: si se hubiera derrumbado a la mitad, el problema habría sido otro y peor.",
    },
    fuentes: [
      { k: "Corrida", v: "8.820 configuraciones · 70 tramos de validación" },
      { k: "Costo", v: "~3× más lento de computar" },
      { k: "Flag", v: "tools/periodic/sweep.py --strict-walk-forward" },
      { k: "Test", v: "verifica que ninguna señal tenga fecha posterior al fin del entrenamiento" },
    ],
  },

  "dd-montecarlo": {
    dato: "Caída peor: 13,9%",
    cap: "montecarlo",
    doble: {
      titulo: "Peor caída esperable del capital",
      antes: { et: "Test de estrés viejo", v: "7,89%", pie: "Sorteaba operaciones sueltas, de a una" },
      despues: { et: "Modelando la realidad", v: "13,9%", pie: "Ventanas de tiempo contiguas, con las tres posiciones simultáneas reales" },
      lectura: "Subestimaba por partida doble: ignoraba que las pérdidas vienen agrupadas y que el bot tiene hasta el 90% del capital expuesto a la vez. Y era el número con el que se había decidido cuánto arriesgar por operación.",
    },
    fuentes: [
      { k: "Freno de emergencia", v: "18% — el número viejo daba una falsa holgura" },
      { k: "Modos", v: "--mode block (correcto) contra --mode trade (cota optimista)" },
      { k: "Tests", v: "15 unitarios sobre las funciones puras" },
      { k: "Límite que queda", v: "re-muestrea el pasado; no contiene eventos tipo ARIA" },
    ],
  },

  /* ─────────────────────────────────────────── el carry ─────────────── */
  "carry-neto": {
    dato: "+$0,03 en 54 días",
    cap: "54-dias",
    doble: {
      titulo: "El rendimiento del carry",
      antes: { et: "Backtest, universo validado", v: "7,95%", pie: "36 monedas aprobadas, con exposición y costos reales" },
      despues: { et: "Lo que corrió de verdad", v: "4,92%", pie: "8 monedas heredadas de la estrategia muerta" },
      lectura: "El 2,6% anualizado que dio el experimento encaja con la fila de abajo, no con la de arriba. El carry no murió: quedó sin medir. Y en 2026, con 8 monedas, la simulación da −1,15%.",
    },
    fuentes: [
      { k: "Causa", v: "una línea: `whitelist()` donde debía decir `approved()`" },
      { k: "Archivo", v: "src/carry_main.py, línea 64" },
      { k: "Liquidaciones cobradas", v: "163, ninguna perdida" },
      { k: "Caída máxima real", v: "0,20% — la neutralidad SÍ se confirmó en vivo" },
      { k: "Muertes del proceso", v: "30 en 54 días, varias por falta de memoria" },
    ],
  },

  "carry-equity": {
    dato: "El tablero mostraba +$3,86",
    cap: "escalar",
    doble: {
      titulo: "Lo que el tablero decía contra lo que había",
      antes: { et: "Equity mostrado", v: "+$3,86", pie: "Reconstruía la caja sumando solo lo realizado" },
      despues: { et: "Equity real", v: "+$0,03", pie: "Descontando el costo de entrada de la posición abierta" },
      lectura: "Cada reinicio le perdonaba al bot lo que ya había gastado, y el equity sumaba funding que ya estaba contado en la caja. Con 30 reinicios, el número mostrado se despegó del verdadero.",
    },
    fuentes: [
      { k: "Archivo", v: "src/carry/portfolio.py, método init()" },
      { k: "Arreglado de raíz", v: "el portfolio del trend deriva TODO de la tabla de operaciones" },
      { k: "Test que lo protege", v: "«el costo de entrada no se pierde al reiniciar»" },
    ],
  },

  /* ──────────────────────────────── el trend (07/08 – 02/11) ──────────── */
  "cagr-trend": {
    dato: "30,1% anual",
    cap: "regla-vieja",
    doble: {
      titulo: "El mismo backtest, medido dos veces",
      antes: { et: "Al 7 de agosto", v: "32,0%", pie: "Seis años de historia" },
      despues: { et: "Al 2 de septiembre", v: "30,1%", pie: "Los mismos seis años más 27 días, en los que el mercado bajó" },
      lectura: "No se rompió nada ni se cambió un parámetro: es la misma estrategia medida sobre una película un poco más larga. Por eso se promete un rango de 15 a 25% y no una cifra con dos decimales.",
    },
    fuentes: [
      { k: "Fuente", v: "patio_de_recreo/HALLAZGO.md, que ya advertía que el número se mueve" },
      { k: "Walk-forward honesto", v: "9,7% anual — el piso del rango" },
      { k: "Verificación", v: "tools/analysis/trend_replay.py" },
    ],
  },

  paridad: {
    dato: "2.409 de 2.409 señales",
    cap: "replay",
    fuentes: [
      { k: "Qué compara", v: "el código real del bot contra el backtest que lo aprobó" },
      { k: "Días", v: "2.409, de marzo de 2020 a octubre de 2026 (re-verificado el 02/11/2026)" },
      { k: "Diferencias", v: "0, en BTC y en ETH" },
      { k: "Antes eran", v: "2.351 el 07/08 y 2.378 el 02/09 — el total crece con los datos, el 100% no" },
      { k: "Estado que calculaba el 02/09", v: "comprado, exposición objetivo 82%" },
      { k: "Estado del bot vivo ese día", v: "comprado, exposición 85% · coincide" },
    ],
    nota: "Esta es la garantía central del proyecto, y el 2 de septiembre se descubrió que llevaba 26 días dándola sobre datos congelados. Los números de arriba son de después de arreglarlo. Desde el 2 de noviembre compara con la comisión que usó el backtest, para medir decisiones y no tarifas.",
  },

  "paper-hoy": {
    dato: "+4,2% en 26 días",
    cap: "hoy",
    doble: {
      titulo: "El bot contra no hacer nada",
      antes: { et: "El bot", v: "+4,2%", pie: "Del 7 de agosto al 2 de septiembre, 14 de esos días en efectivo" },
      despues: { et: "Comprar y esperar", v: "+21,2%", pie: "Mitad Bitcoin, mitad Ethereum, sin tocar nada" },
      lectura: "Cinco veces de ventaja para no hacer nada. Es la mitad mala del trato que se firmó a sabiendas: menos en los años buenos, mucho menos de pérdida en los malos. Medido desde que el bot entró de verdad, va +4,16% contra +3,64%.",
    },
    fuentes: [
      { k: "Consulta", v: "645 registros de la tabla de capital del servidor, 02/09/2026" },
      { k: "Caída máxima", v: "5,0% — el backtest tolera hasta 25,4%" },
      { k: "Órdenes", v: "11, con $0,81 de comisiones totales" },
      { k: "Cambios de señal", v: "1 — con esa muestra no se concluye nada del rendimiento" },
      { k: "Huecos en los datos", v: "0 · muertes del proceso: 0" },
    ],
  },

  "paper-final": {
    dato: "−0,86% en 87 días",
    cap: "cierre-trend",
    fuentes: [
      { k: "Consulta", v: "tablas trend_*_87d del servidor, al archivarlo el 02/11/2026" },
      { k: "Comprar y esperar, mismo período", v: "+18,3% mitad y mitad (BTC +18,8%, ETH +17,8%)" },
      { k: "Peor caída", v: "14,4% — el backtest tolera hasta 25,4%" },
      { k: "Órdenes", v: "41, con $1,52 de comisiones" },
      { k: "Decisiones", v: "111, ninguna salteada" },
      { k: "Cambios de señal", v: "1" },
    ],
  },

  "costo-spot": {
    dato: "0,7 puntos por año",
    cap: "comision",
    doble: {
      titulo: "El mismo backtest, con la comisión de cada mercado",
      antes: { et: "Con la de futuros", v: "33,3%", pie: "Lo que se validó: 0,07% por lado" },
      despues: { et: "Con la de contado", v: "32,7%", pie: "Lo que cobra Binance donde opera: 0,12% por lado" },
      lectura: "Siete décimas por año, porque mueve unas diez veces su capital al año. El veredicto no cambia —con las comisiones multiplicadas por cinco ya rendía 27,9%— pero el número que se prometía era optimista y nadie lo había visto: el bot y el backtest coincidían entre sí.",
    },
    fuentes: [
      { k: "Medición", v: "tools/analysis/trend_replay.py, 02/11/2026, datos hasta el 04/10" },
      { k: "Señales", v: "2.409 de 2.409 idénticas: cambia la tarifa, no las decisiones" },
      { k: "Arreglo", v: "src/trend/live.py cobra la tarifa de contado" },
      { k: "Candado", v: "un test que falla si vuelve la de futuros" },
    ],
  },

  /* ─────────────────────────────── el trader DeepSeek (desde 02/11) ──── */
  "fin-de-semana": {
    dato: "15 → 5 predicciones",
    cap: "criterio-llm",
    doble: {
      titulo: "Un fin de semana de predicciones de ETF",
      antes: { et: "Las que se guardaban", v: "15", pie: "Viernes, sábado y domingo: cinco por día, todas contra el cierre del viernes" },
      despues: { et: "Las que son muestras distintas", v: "5", pie: "Una por ETF y por sesión de Wall Street" },
      lectura: "La misma pregunta guardada tres veces habría achicado el margen de error del veredicto sin agregar ni una gota de evidencia. Se encontró en la revisión del arranque, antes de la primera decisión.",
    },
    fuentes: [
      { k: "Prueba", v: "tests/e2e/test_llm_ciclo.py, contra una base de verdad" },
      { k: "Con el código anterior", v: "15 — el test falló como tenía que fallar" },
      { k: "Arreglo", v: "src/llm_trader/ciclo.py" },
      { k: "Pre-registro", v: "corregido antes de la firma" },
    ],
  },

  "primer-dia": {
    dato: "$0,026 el primer día",
    cap: "primer-dia",
    fuentes: [
      { k: "Consulta", v: "llm_decisiones en el servidor, noche del 02/11/2026" },
      { k: "Cartera 1, con internet", v: "$0,022 · 3 rondas · 7 búsquedas y lecturas · 62 segundos" },
      { k: "Cartera 2, solo precio", v: "$0,003 · 1 ronda · 13 segundos" },
      { k: "Modelo", v: "deepseek-flash, el que dice el pre-registro" },
      { k: "Tope", v: "$0,25 por decisión, $5 por mes" },
    ],
  },

  "signo-pregunta": {
    dato: "607 de 644 filas vacías",
    cap: "dos-bugs",
    doble: {
      titulo: "Lo que el bot sabía contra lo que publicaba",
      antes: { et: "Filas con la decisión", v: "37", pie: "Las del momento en que decide, una por día" },
      despues: { et: "Filas vacías", v: "607", pie: "Los 23 registros por hora que se guardaban sin la decisión adjunta" },
      lectura: "Todo lo que lee «el último registro» caía 23 de cada 24 veces en una fila vacía. La probabilidad de que el mensaje del domingo saliera bien era 1 en 24.",
    },
    fuentes: [
      { k: "Consulta", v: "count(*) filter (where signals is null) sobre la tabla de capital" },
      { k: "Arreglo", v: "src/trend/loop.py — el loop recuerda la decisión del día" },
      { k: "Reparación", v: "script versionado e idempotente, 607 filas reconstruidas" },
      { k: "Tests nuevos", v: "3, uno verificado a mano contra el bug reintroducido" },
    ],
  },

  /* ─────────────────────────────────── decisiones con datos ─────────── */
  "freeze-5": {
    dato: "313 rachas analizadas",
    cap: "threshold",
    doble: {
      titulo: "Congelar al tercer stop en vez del quinto",
      antes: { et: "Lo que ahorraría", v: "+$1.479", pie: "Pérdidas evitadas al cortar antes" },
      despues: { et: "Lo que costaría", v: "−$2.662", pie: "Ganancias no capturadas por haber cortado" },
      lectura: "Neto: −$1.183, un tercio del margen del sistema destruido. Entre el 80 y el 95% de las rachas largas terminaron con una ganancia inmediatamente después. No era una de cada cinco: eran nueve de cada diez.",
    },
    fuentes: [
      { k: "Base", v: "3.542 operaciones históricas sobre seis años" },
      { k: "Rachas de 3+ stops", v: "313" },
      { k: "Bajar de 5 a 4", v: "también negativo: −$782" },
      { k: "Costo del freno", v: "9% del resultado en datos limpios" },
      { k: "Por qué se paga igual", v: "el backtest no contiene eventos tipo ARIA" },
    ],
  },

  "aria-pf": {
    dato: "Profit Factor 3,89",
    cap: "aria",
    doble: {
      titulo: "El par que parecía el mejor del ranking",
      antes: { et: "Profit Factor", v: "3,89", pie: "El más alto de toda la lista" },
      despues: { et: "Operaciones que lo sostienen", v: "39", pie: "En seis años: unas seis por año" },
      lectura: "Estadísticamente irrelevante. Un evento de manipulación no detectado en datos históricos infla el número. De acá salió la regla: cualquier par con PF mayor a 3 y menos de 100 operaciones es sospechoso.",
    },
    fuentes: [
      { k: "Caída", v: "−80% en 24 horas, de $0,90 a $0,18" },
      { k: "Posiciones abiertas", v: "19 consecutivas" },
      { k: "Perdido", v: "~$115" },
      { k: "Rebote posterior", v: "+52% desde el mínimo — la tesis era correcta" },
      { k: "Destino", v: "lista negra permanente" },
    ],
  },

  "frecuencia": {
    dato: "1,7 operaciones por mes",
    cap: "seis-balas",
    doble: {
      titulo: "Lo que hacía falta contra lo que había",
      antes: { et: "Necesario", v: "~60/mes", pie: "Con margen del 0,5% por operación, para +5 a 8% mensual" },
      despues: { et: "Disponible", v: "1,7/mes", pie: "Lo mejor que dejó la tesis predictiva en el período reciente" },
      lectura: "Aunque cada operación fuera excelente, son unos +0,3% mensual: no paga ni el servidor. Margen sin frecuencia no es negocio — se puede tener razón sobre el mercado y no poder cobrarlo.",
    },
    fuentes: [
      { k: "El dato que mata", v: "600 operaciones en 2022–2023 contra 50 en 2024–2026" },
      { k: "Caída", v: "−92%" },
      { k: "Causa", v: "la ineficiencia fue arbitrada por jugadores más rápidos" },
      { k: "Datos bajados", v: "1,3 millones de puntos de interés abierto histórico" },
    ],
  },
};

/** Los que tienen doble columna, para la sección de comparaciones. */
export const COMPARACIONES = Object.entries(EVIDENCIA)
  .filter(([, e]) => e.doble)
  .map(([id, e]) => ({ id, ...e }));
