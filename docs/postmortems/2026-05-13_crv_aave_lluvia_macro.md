# CRV / AAVE de mayo 2026: lluvia macro, no estructural

> **Clase:** HISTÓRICO · **Fecha:** 12-16/05/2026 · **Movido acá:** 03/12/2026
> Texto original de `CLAUDE.md` > "Caso de Estudio", sin reescribir (solo los datos del VPS pasaron a `$VPS*`, ver `docs/private/INFRA.md`). Es anterior al formato de ocho campos de [README.md](README.md).

---

El **13/05/2026** se publicó el PPI de EE.UU. de abril: **+6% anual**, el más alto desde 2022. BTC cayó de $81k a $79.5k en minutos, $700B borrados del S&P, risk-off generalizado. Las altcoins DeFi sufrieron más que BTC (mayor beta al riesgo).

**Impacto en el bot (12-16 mayo):**
- CRV: 5 SL consecutivos LONG (12-13/05) → freezeado el 13/05 22:07 UTC
- AAVE: 5 SL consecutivos LONG (15-16/05) → freezeado el 16/05 07:14 UTC
- DOGE: 4 SL consecutivos (15-16/05) → cerca del freeze
- Pérdida acumulada: ~$77 en CRV+AAVE
- Drawdown del bot: subió de ~3% a 8% en una semana

**Lectura correcta (NO es ARIA):**

| | ARIA (14/04) | CRV/AAVE (mayo) |
|---|---|---|
| Velocidad | -80% en 24h | -15 a -23% en varios días |
| Causa | Manipulación estructural | Macro generalizada (PPI +6%) |
| Volumen del par | Cayó a casi cero | Se mantuvo >$20M |
| Otros pares afectados | No, solo ARIA | Sí, contagio en altcoins DeFi |
| Reversión esperable | Nunca | Cuando el macro mejore |
| Decisión correcta | Blacklist permanente | Esperar unfreeze automático |

**Lecciones reforzadas:**
1. **El freeze cumplió su trabajo**: cortó el sangrado al 5to SL en lugar de seguir abriendo LONG en mercado bajista.
2. **La distinción "es lluvia o es ARIA"** se hace por: velocidad de caída, contagio entre pares, volumen del par. Si el volumen sigue alto y otros pares caen junto, es macro, no estructural.
3. **NO sacar de la whitelist a CRV ni AAVE**: pasaron todos los filtros (3+ años de historia, PF > 1.3 en bull y bear, volumen >$20M). Es un mes malo, no un par roto. Reaccionar al patrón reciente sería overfit al período.
4. **El sensor A debería haberse disparado**: durante esa semana el promedio de percentiles bajó muy por debajo de 25. Es exactamente el caso de uso de los sensores. Implementados el 16/05 — al deploy el sensor A disparó inmediatamente con avg=19.7.
