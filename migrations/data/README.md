# Migraciones de datos

Este directorio guarda scripts ejecutables para cambios en **datos** (no en schema).
Cosas como: limpiar registros viejos, mover datos entre tablas, backfillear, normalizar columnas.

## Diferencia con `migrations/versions/`

| Carpeta | Para qué |
|---|---|
| `migrations/versions/` | Cambios de **schema** (CREATE/ALTER/DROP). Los corre Alembic. |
| `migrations/data/` | Cambios de **datos** (INSERT/UPDATE/DELETE). Se corren a mano una sola vez. |

## Reglas

1. **Nombre con fecha**: `YYYY_MM_DD_descripcion_corta.py`. Cronológico, no por número.
2. **Ejecutables y autocontenidos**: cada script debe correr con `python migrations/data/<archivo>.py`. No pidas args salvo target (`--target=local|vps`).
3. **Hace backup antes de borrar**: si el script va a hacer DELETE, primero crea una tabla `*_backup_YYYYMMDD`.
4. **Imprime conteos antes/después**: el operador tiene que ver qué hizo el script.
5. **Idempotente**: correrlo dos veces no rompe nada (si ya se aplicó, no hace nada).
6. **Una decisión por script**: si tenés que limpiar dos cosas, son dos archivos.
7. **Se commitea ANTES de ejecutarse**: lo que corre en producción tiene que estar en git primero.

## Cómo correrlos

```bash
# Contra DB local (default)
.venv/Scripts/python.exe migrations/data/2026_04_30_clean_funding_rates_vps.py --target=local

# Contra VPS (necesita túnel SSH activo)
.venv/Scripts/python.exe migrations/data/2026_04_30_clean_funding_rates_vps.py --target=vps
```
