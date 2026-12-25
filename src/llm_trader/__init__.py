"""
Trader DeepSeek (EXP-04, desde 02/11/2026).

Un LLM decide una vez por día cuánto tener de siete activos de cinco familias
(cripto, acciones, oro, bonos, petróleo). Corre en paper, en seis carteras de
$1.000 (las cuatro primeras arrancaron juntas el 02/11; la 5, el 11/11; la 6,
con su primera decisión desde el 16/11):

  1. deepseek_internet   DeepSeek con precios + búsqueda y lectura en internet
  2. deepseek_precio     DeepSeek solo con precios (sin noticias)
  3. comprar_y_esperar   la canasta en partes iguales, sin tocarla nunca
  4. azar                pesos al azar, cambiando tan seguido como la cartera 1
  5. deepseek_cortos     la 1 con permiso para vender en corto (EXP-05)
  6. deepseek_apalancado la 5 con apalancamiento hasta 3x, interés y
                         liquidación (EXP-06)

La 3 y la 4 son la vara. La diferencia entre la 1 y la 2 responde la pregunta del
experimento: ¿mirar noticias suma algo? El pre-registro, con qué cuenta como
éxito, está en reports/experimentos/04_trader_deepseek.md. La 5 responde otra:
¿poder ganar con las caídas la hace mejor que la 1? (05_cartera_con_cortos.md).
La 6: ¿sabe DeepSeek cuándo apostar fuerte? (06_cartera_apalancada.md).

Mismo patrón que src/trend/ (Mandamiento 4):
  core.py       lógica pura: activos, validación de la respuesta, órdenes, azar, margen
  consigna.py   lo que se le dice al modelo: instrucciones, datos, herramientas
  cerebro.py    I/O: la API de DeepSeek (chat con herramientas, búsqueda, saldo)
  mercado.py    I/O: precios de Binance (cripto) y Yahoo (ETFs)
  portfolio.py  contabilidad de cada cartera, derivada de llm_trades (+ llm_intereses)
  ciclo.py      la decisión del día de las seis carteras
  ejecucion.py  las órdenes pendientes: cripto enseguida, ETFs en la apertura
  vigia.py      el margen de la 6, precio a precio, y su liquidación
  loop.py       el reloj: snapshots, órdenes en la apertura, predicciones
"""
