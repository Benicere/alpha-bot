# Sweep contaminado por pares malos (15/04/2026)

> **Clase:** HISTÓRICO · **Fecha:** 15/04/2026 · **Movido acá:** 03/12/2026
> Texto original de `CLAUDE.md` > "Caso de Estudio", sin reescribir (solo los datos del VPS pasaron a `$VPS*`, ver `docs/private/INFRA.md`). Es anterior al formato de ocho campos de [README.md](README.md).

---

El sweep original (10/04/2026) usaba TODOS los pares en la DB, incluyendo ARIA, SIREN, meme tokens, tokenized stocks. Esos pares inflaban el PF aparente del sweep porque el backtest encontraba "edge" en la volatilidad manipulada.

**Fix implementado**: el sweep ahora filtra explícitamente por la lista `approved` de `config/pairs.yaml` — 19 pares con 3+ años de historia y >$20M de volumen, excluidos los de `non_crypto_bases` y `permanent_blacklist` del mismo archivo. El DB query es:
```sql
WHERE symbol = ANY(%s)  -- APPROVED_PAIRS
```

Resultado: el nuevo sweep (P15/P97) con pares limpios dio PF similar (1.65) pero con **mucha más confianza** — no está inflado por outliers manipulados.
