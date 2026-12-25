# 0007 — El collector no descubre pares: solo recolecta la whitelist
> Clase: HISTÓRICO · Estado: VIGENTE · Fecha: 15/04/2026
> Origen: `CLAUDE.md` > "Filosofía del Collector", "Decisiones de diseño importantes" y features 7, movida acá el 03/12/2026.

## Contexto
El collector filtraba el top 30 por volumen y "aprobaba" los buenos. El universo de Binance crece
con pares manipulados o tokenizados nuevos (ARIA, SIREN, RIVER) que ningún filtro automático anticipa.

## Decisión
Se invierte la lógica:
- El collector recolecta solo los pares de `config/pairs.yaml > whitelist`.
- La whitelist se actualiza a mano cada 2-3 meses con `tools/periodic/discovery.py`.
- La historia mínima (3 años de funding) se consulta contra la API de Binance, no contra la base local.
- El sweep usa solo `config/pairs.yaml > approved`, para que outliers manipulados no inflen el PF.

## Por qué
Ver el [sweep contaminado](../postmortems/2026-04-15_sweep_contaminado.md) y el
[colapso de ARIA](../postmortems/2026-04-14_colapso_de_aria.md). La base local solo tiene lo que se
bajó; Binance tiene todo. 3 años (y no 6) alcanzan para un ciclo alcista y uno bajista completos sin
excluir los pares nacidos en 2021-2022.

## Consecuencias
Agregar un par es una decisión humana (regla: no tocar la whitelist sin aprobación del autor).
Hoy la whitelist es BTC y ETH. Detalle del proceso en
[ARCHIVED_STRATEGIES.md](../ARCHIVED_STRATEGIES.md).

## Qué la reabriría
Una estrategia que necesite un universo dinámico, con un filtro validado contra manipulación.
