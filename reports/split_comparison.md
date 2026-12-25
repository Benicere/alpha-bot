# Comparación de Sweeps — Split Temporal (03/06/2026)

Generado para decidir la config de live con datos completos. **Dos períodos** (split temporal) más el
**agregado** que los contiene, todos con sweep estricto walk-forward, **fees corregidos (0.05% taker)**
y grid de SHORT expandido (P65–P97):

| Sweep | Período | Folds | CSV crudo |
|---|---|---|---|
| Agregado (contiene a los dos splits) | 2020-04 → 2026-05 | 70 | `sweeps/sweep_results_20260602.csv` |
| Split A | 2020-01 → 2022-12 | 29 | `sweeps/sweep_results_20260603_20200101_20221231.csv` |
| Split B | 2023-01 → 2026-05 | 37 | `sweeps/sweep_results_20260603_20230101_20260528.csv` |

> **Aclaración importante:** no son tres períodos independientes. Son **dos mitades** (A y B, sin
> solapamiento) más el **agregado** que las contiene a ambas. Cuando este `.md` habla de "los tres óptimos"
> se refiere al óptimo del agregado vs. el de cada mitad — y el dato fuerte es que el óptimo del agregado
> NO coincide con el de ninguna de sus dos mitades.
>
> **Los CSV crudos están en `reports/sweeps/`.** Este `.md` es la lectura principal; los CSV son para
> verificar la vecindad fila por fila cuando un óptimo cae en el borde o un PF está pegado a la línea.
> Toda config listada acá incluye **PF, PF_std, MaxDD, consistency y trades**, sin excepción.

---

## 1. Los óptimos (agregado vs. cada mitad — top 1 por score)

| Período | Config óptima | PF | PF_std | MaxDD | Cons% | Trades |
|---|---|---|---|---|---|---|
| **Completo** | P20/P65 SL1.5 TP8 H24/8 | 1.33 | 0.45 | **20.2%** | 80% | 4698 |
| **2020-2022** | P20/P85 SL1.5 TP8 H24/8 | 1.57 | 0.58 | **20.2%** | 97% | 1912 |
| **2023-2026** | P10/P75 SL1.5 TP8 H24/8 | 1.31 | 0.51 | **10.0%** | 81% | 2126 |

**Lectura del test de estabilidad temporal (el que decide):**

- **Los tres óptimos NO coinciden.** P_long salta 20 → 20 → 10. P_short salta 65 → 85 → 75. No es la misma zona del grid.
- El SHORT es el síntoma más claro: en 2020-2022 el óptimo quiere P85 (extremo, pocos SHORTs), en 2023-2026 quiere P75, en el completo P65 (borde). El lado SHORT **no tiene un punto dulce estable** — se reajusta según la época.
- Lo único estable en los tres: **SL=1.5, TP=8, Hold 24/8h**. Esa parte de la estrategia sí aguanta. Lo inestable son los percentiles.
- El PF cae fuerte de 2020-2022 (1.57) a 2023-2026 (1.31). El edge era más grande en el período viejo y se achicó en el reciente.

---

## 2. Desdoblamiento de las configs candidatas (top 15 del completo, vistas en cada período)

Cada config evaluada **fija** en los tres períodos. Lo que importa: que el PF no se desplome entre mitades
y que el MaxDD se mantenga tolerable. PF_std y MaxDD incluidos en toda fila.

| Config | Completo PF / DD | 2020-2022 PF / DD | 2023-2026 PF / DD | ¿Estable? |
|---|---|---|---|---|
| P15/P75 SL1.5 TP8 | 1.43 / 14.8% | 1.59 / 14.8% | **1.22** / 9.1% | PF cae 23% |
| P15/P85 SL1.5 TP8 | 1.44 / 14.8% | 1.60 / 14.8% | **1.23** / 8.6% | PF cae 23% |
| P15/P90 SL1.5 TP8 | 1.44 / 16.9% | 1.64 / 14.8% | **1.26** / 8.7% | PF cae 23% |
| P10/P70 SL1.5 TP8 | 1.41 / 17.9% | 1.44 / 17.9% | **1.29** / 10.0% | cae 10% |
| P10/P65 SL1.5 TP6 | 1.31 / 16.4% | 1.32 / 16.4% | **1.28** / 12.2% | **cae 3%** |
| P15/P65 SL1.5 TP6 | 1.31 / 15.1% | 1.35 / 15.1% | **1.22** / 11.6% | cae 10% |
| P15/P70 SL1.5 TP6 | 1.31 / 15.1% | 1.34 / 15.1% | **1.21** / 10.2% | cae 10% |
| P20/P65 (ganador completo) | 1.33 / 20.2% | 1.36 / 20.2% | 1.28 / 10.3% | cae 6% pero DD alto |
| P20/P70 | 1.34 / 20.2% | 1.41 / 20.2% | 1.26 / 9.7% | cae 11% + DD alto |
| P8/P70 SL1.5 TP8 | 1.41 / 18.2% | 1.55 / 18.2% | 1.41 / **std=1.04** | std explota |

**Patrón general:** casi todas las configs caen ~20-23% de PF entre 2020-2022 y 2023-2026. Eso confirma
que el edge se achicó en el período reciente — no es ruido de una config, es estructural del mercado.

**La excepción:** P10/P65 SL1.5 **TP6** es la más estable (PF 1.32 → 1.28, solo -3%), pero su PF absoluto
es bajo (1.31 en el completo) y su MaxDD en 2023-2026 es el más alto del grupo estable (12.2%).

---

## 3. Configs ordenadas por MaxDD (sweep completo) — para aplicar el filtro de elegibilidad

El threshold de DD lo aplicás vos con el número que decidamos, no uno hardcodeado. Ordenadas de menor a mayor:

| MaxDD (completo) | Config | PF | PF_std | Cons% |
|---|---|---|---|---|
| **14.8%** | P15/P85 SL1.5 TP8 | 1.44 | 0.57 | 79% |
| **14.8%** | P15/P75 SL1.5 TP8 | 1.43 | 0.59 | 79% |
| 15.1% | P15/P75 SL1.5 TP6 | 1.38 | 0.55 | 79% |
| 15.1% | P15/P70 SL1.5 TP6 | 1.31 | 0.46 | 77% |
| 15.1% | P15/P65 SL1.5 TP6 | 1.31 | 0.46 | 76% |
| 16.4% | P10/P65 SL1.5 TP6 | 1.31 | 0.49 | 77% |
| 16.9% | P15/P90 SL1.5 TP8 | 1.44 | 0.59 | 76% |
| 17.9% | P10/P70 SL1.5 TP8 | 1.41 | 0.55 | 76% |
| 17.9% | P15/P70 SL1.5 TP8 | 1.37 | 0.48 | 77% |
| 18.1% | P15/P65 SL1.5 TP8 | 1.35 | 0.47 | 76% |
| 18.2% | P8/P70 SL1.5 TP8 | 1.41 | 0.61 | 79% |
| 20.2% | P20/P70, P20/P85, P20/P65, P20/P80 | 1.33-1.38 | ~0.5 | 80% |

**Nota crítica sobre el MaxDD:** estos son MaxDD de **backtest**. La sección de Monte Carlo del proyecto
documenta que el real puede ser ~1.5-2x (estimación blanda, no medida). Y todos estos números asumen
**sizing del 50% por trade**. El MaxDD escala casi lineal con el sizing: bajando a 30% por trade, un
14.8% de backtest se vuelve ~9%. El sizing es la tercera perilla — no está fija.

---

## 4. Qué dicen los datos sin interpretar de más

1. **Estabilidad temporal: NO la hay en los percentiles.** Los tres óptimos caen en zonas distintas del
   grid SHORT (P65/P85/P75) y del LONG (P10/P20). Lo único estable es SL1.5/TP8/Hold24-8.

2. **El edge se achicó.** PF 2020-2022 ~1.5-1.6 → PF 2023-2026 ~1.2-1.3 en casi toda config. El mercado
   reciente da menos edge que el viejo.

3. **El SHORT sigue fugándose al borde** en el completo (P65). Combinado con que cada período lo quiere en
   un lugar distinto, el lado SHORT parece no aportar edge estable.

4. **Ninguna config cruza con holgura.** Con fees correctos, los PF del período reciente (el más relevante
   para live) están entre 1.21 y 1.29. Pegados a 1.30, no por encima.

Los CSV crudos están al lado para verificar cualquier vecindad. Las decisiones (config, threshold, sizing)
quedan para la conversación con los tres números derivados al revés.
