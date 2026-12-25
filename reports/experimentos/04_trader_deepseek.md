# EXP-04 — Trader DeepSeek: ¿un LLM que lee noticias decide mejor que la moneda?

> **Pre-registrado el 02/11/2026, ANTES de la primera decisión.** El experimento
> no arranca hasta que se carga la clave de DeepSeek, así que todo lo de abajo
> está escrito sin haber visto un solo resultado. Los criterios no se renegocian
> después: si queda "justo por debajo", está muerto igual. Misma regla que
> EXP-01 a 03, ALT-01 a 05, el patio y `afuera/`.
>
> **Firma del autor:** 05/11/2026. Acepto el resultado que salga, sea cual sea.
> *(Firmado después del arranque, con 28 predicciones ya resueltas, 14 de ellas de la
> cartera 1. Los criterios no cambiaron desde antes de la primera decisión.)*
>
> **Arranque**: 02/11/2026, 21:15 de Nueva York (23:15 en Argentina): las cuatro carteras
> decidieron juntas. **Veredicto**: 01/05/2027, a los 180 días. *(Anotado el día del
> arranque; no cambia ningún criterio.)*

> **Nota del 11/11/2026 (no cambia ningún criterio)**: se sumó una quinta cartera, la 1 con
> permiso para vender en corto, como experimento aparte (`05_cartera_con_cortos.md`). Lo que
> reciben la 1 y la 2 quedó idéntico (lo ata `tests/test_llm_cortos.py`), y el contador de este
> experimento sigue desde el 02/11.

## La pregunta

Hay gente que vive de tradear decidiendo con lo que ve en el precio más las
noticias y el contexto. Un LLM con acceso a internet puede hacer lo mismo,
todos los días, sin cansarse ni enamorarse de una posición.

> **¿Un LLM que decide una vez por día con precios + noticias tiene alguna
> ventaja medible? Y si la tiene, ¿viene de las noticias o solo de los precios?**

## Por qué se mide en paper y no con backtest

Es el único caso del proyecto en que el backtest es **imposible de hacer
honesto**: el modelo ya leyó en su entrenamiento lo que pasó después de
cualquier fecha histórica. Si se le pregunta "¿comprás BTC el 10/11/2022?", ya
sabe cómo terminó. Para un LLM, el paper en vivo no es la alternativa barata: es
el único método limpio.

## Lo que ya se sabía antes de empezar (y el prior honesto)

- **López-Lira y Tang (Univ. de Florida, 2023-2025)**: ChatGPT leyendo titulares
  acierta el **51%** por titular; la ventaja aparece solo sumando muchas empresas
  y muchos días. La última versión del estudio dice que lo que el modelo lee
  bien es la **reacción inmediata** a la noticia: justo la parte que se llevan
  los más rápidos.
- **Alpha Arena (Nof1, oct-nov 2025)**: varios LLMs operando cripto con $10.000
  reales cada uno. Ganó Qwen 3 Max con +22% en 17 días: el tipo de número que da
  la suerte con varios competidores y dos semanas y media.

**Prior**: lo más probable es que NO le gane a comprar y esperar. Vale la pena
igual porque es barato (~$1-2 por mes) y, bien armado, en meses se aprende algo.

## Diseño

**Activos (7, cinco familias poco correlacionadas)**: BTC y ETH (Binance spot),
SPY (S&P 500), QQQ (Nasdaq 100), GLD (oro), TLT (bonos largos), USO (petróleo).
ETFs y no índices porque un índice no se puede comprar.

**Cuatro carteras de papel de $1.000, que arrancan el mismo día**:

| # | Cartera | Qué hace |
|---|---|---|
| 1 | `deepseek_internet` | DeepSeek con precios + **búsqueda y lectura en internet** (API Search/Fetch de DeepSeek) |
| 2 | `deepseek_precio` | DeepSeek con **los mismos precios y la misma consigna**, sin internet |
| 3 | `comprar_y_esperar` | Los siete en partes iguales, comprados una vez y nunca tocados |
| 4 | `azar` | Pesos al azar (Dirichlet), cambiando tan seguido como la cartera 1 |

**La lectura**: 1 contra 2 mide si las noticias suman; 1 contra 3, si operar
suma; 1 contra 4, si es algo más que suerte con el mismo nivel de rotación.

**Reglas que valen para las cuatro**:
- Solo comprado o en efectivo, sin apalancamiento ni cortos (suma de pesos ≤ 100%).
- Una decisión por día a las **16:30 de Nueva York** (media hora después del
  cierre, con su horario de verano), **la primera también**: si la clave llega a
  la mañana, el experimento arranca esa tarde. *(Corregido el 02/11, antes de la
  firma: decía que el arranque no esperaba. Eso hacía a la primera decisión
  distinta de todas —ETFs vistos con la sesión abierta— y dejaba más de 26 h
  hasta la segunda.)*
- Cripto se ejecuta enseguida; los ETFs, **en la apertura del día hábil
  siguiente, al precio de apertura**. Nadie opera con un precio que no existía.
- Costos por lado: 0,12% en cripto (0,10% de Binance + 0,02% de deslizamiento),
  0,05% en ETFs.
- Modelo: `deepseek-flash` (V4.1, modo razonamiento). Se anota en cada decisión
  el modelo que DeepSeek dice haber usado.
- Límites por decisión: 10 rondas de herramientas, $0,25. Tope mensual: $5.

**Lo que da el modelo por cada activo, cada día**: peso objetivo, probabilidad
de que el próximo cierre sea más alto (cripto: dentro de 24 h), horizonte, tesis
y "qué me haría cambiar de idea". Ve sus últimas cinco decisiones como memoria.

Todo vive en `src/llm_trader/` (los parámetros, en `core.py`, por la misma razón
que los del trend: ARCHITECTURE.md E3).

## Qué se mide, y qué cuenta como resultado

### 1. Plomería — evaluable en las primeras 2 semanas

- Las carteras 1 y 2 deciden **todos los días** (healthcheck SLO-1, 26 h).
- Menos de 1 decisión fallida cada 10.
- El gasto real (saldo de la cuenta) queda dentro de ±30% de la estimación.

Si la plomería falla, se arregla antes de leer cualquier otra cosa.

### 2. Las predicciones — el criterio PRINCIPAL, a los 180 días

El capital tarda años en decir algo (el trend necesitaba ~4,7). Las
probabilidades juntan evidencia mucho más rápido: siete por día y por cartera.

Se evalúa **a los 180 días del arranque**, sobre la cartera 1, contando solo las
predicciones distintas de 50% ("no sé" no es acertar ni errar). El intervalo de
confianza se saca con **bootstrap por días** (los siete activos de un mismo día
se mueven juntos y no son siete muestras independientes).

Una predicción de ETF hecha sin sesión nueva de por medio (sábado, domingo,
feriado) **no se guarda**: se resolvería contra el mismo cierre que la del último
día hábil, y sería la misma muestra contada dos o tres veces. Las de cripto sí,
porque opera todos los días. *(Agregado el 02/11, antes de la firma.)*

| Veredicto | Condición (todas juntas) |
|---|---|
| **VIVE** | aciertos ≥ 55% **y** el intervalo del 95% no incluye el 50% **y** Brier < 0,250 **y** Brier de la 1 < Brier de la 2 |
| **VIVE SIN NOTICIAS** | lo mismo, pero la 2 empata o le gana a la 1: la ventaja no viene de internet |
| **MUERTO** | cualquier otra cosa |

Por qué 55% y 180 días: para distinguir un 55% de una moneda con 80% de
potencia hacen falta ~780 predicciones independientes. Con cinco grupos que se
mueven poco juntos (cripto, acciones, oro, bonos, petróleo), eso es del orden de
medio año. **Una ventaja del 51-52% como la de López-Lira no se va a poder ver en
este experimento** (harían falta años): el diseño solo detecta una ventaja grande.

### 3. El capital — informativo, NO decide nada

A los 180 días se informa el resultado de las cuatro carteras, su peor caída y
sus comisiones. No se saca ninguna conclusión de eso: medio año de capital es
ruido, como lo fueron los 87 días del trend.

**Ninguna cartera pasa a dinero real por este experimento**, salga como salga.
Si VIVE, lo que corresponde es otro pre-registro, más largo y con más activos.

## Qué corta el experimento antes de tiempo

- **Cambia el modelo** (el campo `modelo` de las decisiones pasa a otro): se
  corta ahí, se anota, y se decide si arrancar de cero. Medir dos modelos
  mezclados es medir ninguno.
- **El gasto se sostiene por encima del tope** mes tras mes: se revisa el diseño
  (rondas, tokens), no se sube el tope a ciegas.
- **Se toca la consigna de una sola de las dos carteras de DeepSeek**: deja de
  medir las noticias y pasa a medir la redacción. Si hay que cambiarla, se
  cambian las dos y el contador vuelve a cero.

## Qué NO dice este experimento, salga como salga

- No dice si un trader humano con noticias gana o pierde: dice qué pasa con
  **este** modelo, **esta** consigna y **estos** siete activos.
- No dice nada de horizontes cortos (intradiario): ahí la velocidad manda y un
  LLM tarda minutos en contestar.
- No valida plata real: un paper sin broker no mide la ejecución real de ETFs.

## Dónde mirar

- Tablero: `localhost:3010` (`scripts/ver_tablero.bat`). La sección "¿Acierta?"
  es la del criterio principal.
- Estado: `.venv/bin/python -m tools.ops.status` en el VPS.
- Saldo y clave: `.venv/bin/python -m tools.ops.deepseek`.
