# Colapso de ARIA (14/04/2026)

> **Clase:** HISTÓRICO · **Fecha:** 14/04/2026 · **Movido acá:** 03/12/2026
> Texto original de `CLAUDE.md` > "Caso de Estudio", sin reescribir (solo los datos del VPS pasaron a `$VPS*`, ver `docs/private/INFRA.md`). Es anterior al formato de ocho campos de [README.md](README.md).

---

ARIA cayó -80% en el mismo día (de $0.90 a $0.18). El bot abrió 19 LONG consecutivos con SL de 1.5% cada uno antes de que se implementara el freeze. Total perdido en ARIA: ~$115.

**Lección principal**: funding extremadamente negativo puede significar dos cosas distintas:
1. Demasiados shorts especulativos → revierte (el edge de la estrategia)
2. El mercado sabe algo → colapso por evento fundamental (hack, rug pull, insolvencia)

El bot no distingue entre los dos. El pair freeze es la solución: detiene el sangrado y entra en modo observación.

**Lección secundaria (para el collector)**: ARIA tenía PF=3.89 en el backtest con 39 trades en 6 años. Parecía top 1. Pero 39 trades en 6 años son ~6.5 trades/año — estadísticamente irrelevante. Un evento de black swan en los datos (como un pump-and-dump no detectado en el período 2020-2024) infla artificialmente el PF. El par terminó en PERMANENT_BLACKLIST. La lección: **cualquier par con PF > 3.0 y menos de 100 trades es sospechoso**.

**ARIA está actualmente freezeada y en PERMANENT_BLACKLIST.** No vuelve, ni si el precio se recupera. El evento confirmó manipulación estructural del par.
