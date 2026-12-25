# ALT-03 — Basis trade con futuros trimestrales (pre-registrado 12/06/2026)

> Firmado ANTES de descargar datos de trimestrales y de correr cualquier backtest.

## Hipótesis

Los futuros trimestrales de BTC/ETH cotizan normalmente ARRIBA del spot
(contango): el mercado paga por apalancamiento a plazo. Ese premio (la "base")
converge a cero en el vencimiento POR CONTRATO — no es una apuesta, es
aritmética del producto. Cash-and-carry clásico: comprás spot, shorteás el
trimestral, y embolsás la base anualizada sin riesgo direccional. Es el primo
formal del carry de funding (ALT-01), con una diferencia clave: acá el
rendimiento queda FIJADO al entrar (la base que ves es la que cobrás si
aguantás al vencimiento), mientras que el funding flota cada 8 horas.

## Criterio de muerte (FIRMADO ANTES DE CORRER — no se renegocia)

1. **Base anualizada mediana al entrar (2022-2026) ≥ 8% neta de costos** (misma
   vara que el carry: abajo de eso es un plazo fijo con pasos extra) → **MUERTO**.
2. **Ningún trimestre con resultado neto negativo** asumiendo hold a vencimiento
   (la convergencia es mecánica; si aun así un trimestre da negativo es porque
   la base de entrada no cubrió los costos — señal de que el premio ya no
   existe) → **MUERTO**.
3. **Persistencia**: la base ≥ 8% anualizada tiene que haber estado disponible
   en al menos la mitad de los trimestres del período. Si solo apareció en el
   bull 2021 y nunca más, está arbitrada → **MUERTO**.

## Método

- Datos: klines diarios de los contratos trimestrales USDT-M expirados de BTC y
  ETH (Binance Vision, símbolos tipo `BTCUSDT_240628`) + spot proxy (perp de la
  DB; la diferencia perp-spot es ~0 por el anclaje del funding y queda anotada
  como supuesto).
- Para cada contrato: base anualizada al inicio de su vida útil operable
  (~90 días antes del vencimiento), resultado del hold a vencimiento neto de
  costos (entrada: taker spot 0.10% + taker futuro 0.05% + slippage 0.02% c/u;
  salida: la pata futura expira sola, la spot se vende con 0.12%).
- Reportar por trimestre 2022-2026: base de entrada, APY neto realizado.

## Resultados (corrido 12/06/2026)

34 trimestres evaluados (BTC + ETH, contratos expirados 2022-2026, klines
oficiales de Vision). CSV: `basis_results.csv`.

- APY mediano: **5.15%** (criterio: ≥8%) — abajo del costo de oportunidad.
- Trimestres netos negativos: **6/34** (criterio: 0) — incluye backwardation
  fea en 2025 (ETH jun-25: -13.9% anualizado).
- Base ≥8% anualizada disponible: **29%** de los trimestres (criterio: ≥50%).
  El premio gordo existe solo en bull eufórico (2024: 12-24% APY).

## Veredicto (cerrado 12/06/2026)

**MUERTO** como mecánica standalone: la base mediana no paga ni el earn, y un
tercio del tiempo ni siquiera cubre costos.

**Nota honesta para el futuro (NO renegocia el veredicto):** la base se conoce
ANTES de entrar — es el único de los 4 ángulos donde el rendimiento es
observable upfront. Una versión oportunista (entrar SOLO cuando la base ≥8%
anualizada, que pasó el 29% del tiempo con APY ~15% promedio en esos
trimestres) sería un COMPLEMENTO natural del carry de funding (ALT-01), no una
estrategia en sí: mismo capital, misma infraestructura spot, y se rota entre
"cobrar funding" y "cobrar base" según cuál pague más. Queda anotado para la
fase de diseño si el autor decide implementar el carry.
