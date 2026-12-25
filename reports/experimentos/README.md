# Experimentos post-campaña (11/06/2026)

> Registro ORDENADO de los tres ángulos que quedaron sobre la mesa después de que
> la campaña del 10-11/06 demostrara que la receta original (mean reversion de
> funding por percentil global) no tiene edge operable. Cada experimento tiene su
> archivo numerado con: hipótesis, **criterio de muerte pre-registrado ANTES de
> correr nada**, método, resultados y veredicto. Regla de la casa: el criterio no
> se renegocia después de ver los números.

| # | Experimento | Hipótesis | Estado | Veredicto |
|---|---|---|---|---|
| 01 | [Percentil por par](01_percentil_por_par.md) | La vara global mezclaba distribuciones; medido contra la historia propia de cada par, el edge podría aparecer | CERRADO | **MUERTO** (salto de zona entre períodos) |
| 02 | [Señal compuesta funding+OI](02_senal_compuesta_oi.md) | Exigir confirmación de open interest filtra los falsos extremos | CERRADO | **MUERTO** (salto de zona + señal evaporada: 600→50 trades) |
| 03 | [Carry delta-neutral](03_carry_delta_neutral.md) | Dejar de predecir el funding y cobrarlo (long spot + short perp) | CERRADO | **PASA** (APY real ~8-11%, plan B) |
| 04 | [Trader DeepSeek](04_trader_deepseek.md) | Un LLM que decide una vez por día con precios + noticias tiene ventaja medible, y viene de las noticias | EN CURSO (02/11/2026, paper) | pendiente: se evalúa a los 180 días del arranque |
| 05 | [Cartera con cortos](05_cartera_con_cortos.md) | Poder vender en corto hace mejor a la cartera 1 | EN CURSO (11/11/2026, paper) | pendiente: 10/05/2027 |
| 06 | [Cartera apalancada](06_cartera_apalancada.md) | DeepSeek sabe cuándo apostar fuerte: con hasta 3x, interés y liquidación, le gana a la 5 y acierta más los días en que se apalanca | EN CURSO (desde su primera decisión, paper) | pendiente: 180 días después |

**Contexto de partida (la vara contra la que se compara todo):** config muerta
P12 long-only = PF 0.85 honesto; mejor candidato de TODA la campaña = PF 1.21
inestable; piso de siempre del proyecto = PF > 1.3 CON estabilidad temporal.
