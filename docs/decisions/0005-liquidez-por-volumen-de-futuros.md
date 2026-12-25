# 0005 — La liquidez se mide con el volumen de futuros, no con la capitalización
> Clase: HISTÓRICO · Estado: VIGENTE (estrategia de funding, apagada desde el 13/06/2026) · Fecha: 11/04/2026
> Origen: `CLAUDE.md` > "Decisiones de diseño importantes" y feature 1, movida acá el 03/12/2026.

## Contexto
Antes de abrir un trade hay que saber si el par tiene profundidad suficiente para el stake.

## Decisión
Filtro de liquidez: volumen de 24 h en Binance Futures ≥ $20M.

## Por qué
Una cripto puede tener capitalización alta y poco volumen en futuros. El volumen de futuros es lo
que mide la profundidad real del libro de órdenes donde opera el bot.

## Consecuencias
`src/execution/risk/liquidity.py` lo aplica; el mismo umbral se usa para entrar a la whitelist.

## Qué la reabriría
No quedó escrito. Operar en otro mercado (spot) o con stakes mucho más grandes.
