# Alternativa — Camino post-mortem de la tesis predictiva (12/06/2026)

## Por qué falló lo anterior (justificación, al hueso)

La tesis "predecir la reversión cuando el funding está extremo" murió tres
veces con tres mejoras distintas, todas con criterio pre-registrado:

1. **Percentil global** (campaña 10-11/06): PF honesto 0.85-1.21. Pierde.
2. **Percentil por par** (EXP-01): la zona óptima salta de lugar en cada
   período. Lo que ganaba en 2020-22 no existe en 2023-26.
3. **Funding + confirmación de OI** (EXP-02): la mejor versión de la idea —
   el filtro SÍ enriquecía (PF 1.7-1.9 en screening) — pero la señal pasó de
   600 trades (2022-23) a **50 trades (2024-26)**. El crowding genuino ya casi
   no ocurre: la ineficiencia fue arbitrada por jugadores más rápidos.

**La cuenta del edge mensual que no cierra**: para ganancia significativa el
proyecto necesita PF ≥ 1.3 estable ≈ edge ≥ 0.5%/trade con ~60 trades/mes ≈
+5-8%/mes. Lo mejor que dejó la tesis predictiva en el período RECIENTE:
~50 trades en 30 meses (1.7/mes) — aunque el PF fuera 2.0, son ~+0.3%/mes.
**No hay frecuencia: no hay negocio.** No es un problema de parámetros, es
que la materia prima (extremos de funding con crowding real) se extinguió.

## El camino vivo y validado: carry delta-neutral (EXP-03)

Único sobreviviente de los 3 ángulos, CON stress tests pasados:
- APY neto mediano 16.5% simulado / **~8-11% con capital realista**.
- 0% probabilidad de año negativo (bootstrap 5.000 años), peor mes -0.75%,
  maxDD histórico -1.46%, aguanta costos al triple, bull y bear (2022: +5.3%).
- Mecánica: long spot + short perp, cobrar el funding en vez de predecirlo.
- Es la MISMA familia de mecánica de mercado que el bot ya entiende (funding),
  pero del lado del que cobra, no del que apuesta.

**Qué falta para implementarlo** (orden sugerido):
1. Conexión spot de Binance en el executor (hoy solo futuros USDT-M).
2. Apertura/cierre atómico de las 2 patas + manejo de base spot-perp.
3. Paper trading delta-neutral 60-90 días con el pipeline de datos actual
   (el funding settled ya se recolecta y verifica — el candado del 10/06).
4. Riesgos a modelar antes de live: margen de la pata short en squeezes,
   riesgo de exchange único, colas de retiro en estrés.

## Otras mecánicas candidatas (NO validadas — solo para explorar con el mismo
método de pre-registro si el carry no alcanza)

- **Basis trade calendarizado**: spread spot vs futuros trimestrales (cuando
  vuelvan a listar con liquidez). Misma lógica de carry, otra pata.
- **Arbitraje de funding ENTRE exchanges**: cobrar funding alto en exchange A
  y pagarlo bajo en B, delta-neutral cruzado. Requiere infra multi-exchange.
- **Liquidation cascades**: proveer liquidez post-cascada (los datos de
  liquidaciones ya se recolectan vía WebSocket). Inexplorado en el proyecto.

Regla de la casa para cualquiera de estas: hipótesis + criterio de muerte
firmado ANTES de mirar un solo backtest, igual que EXP-01/02/03.
