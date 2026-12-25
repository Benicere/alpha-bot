# 0006 — En paper, el SL y el TP se ejecutan al precio del nivel
> Clase: HISTÓRICO · Estado: VIGENTE (estrategia de funding, apagada desde el 13/06/2026) · Fecha: 11/04/2026
> Origen: `CLAUDE.md` > "Decisiones de diseño importantes" y "Dos ciclos concurrentes", movida acá el 03/12/2026.

## Contexto
El bot original chequeaba salidas cada hora y ejecutaba el SL al precio de mercado de ese momento,
no al precio del SL.

## Decisión
El exit loop corre cada 2 minutos con precios en tiempo real de Binance, y el SL/TP se ejecuta al
precio del nivel (simula una stop order y una limit order del exchange).

## Por qué
En real, Binance ejecuta los stops al precio del trigger. El paper tiene que hacer lo mismo para que
lo medido sea lo que pasaría con plata.

## Consecuencias
Dos loops con cadencias distintas (señales 1 h, salidas 2 min). El paper no modela deslizamiento en
el stop.

## Qué la reabriría
Pasar a real con órdenes stop del exchange (el paper dejaría de ser la referencia) o medir
deslizamiento real que lo invalide.
