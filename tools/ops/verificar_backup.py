"""
¿El backup sirve? Lo restaura de verdad y lo verifica.

## Por qué existe (09/09/2026)

El proyecto tenía backups desde junio y **cero evidencia de que alguno se
pudiera restaurar**. Un backup sin restauración probada no es un backup: es un
archivo grande que da tranquilidad falsa. Se descubre que no servía el día que
hace falta, que es el peor día posible.

Esto restaura el backup en una base temporal aparte, cuenta lo que hay adentro,
verifica que el esquema tenga las tablas que el bot necesita, y borra la copia.
No toca `alpha_bot` ni el VPS: solo lee el archivo.

## Uso

    .venv/Scripts/python.exe -m tools.ops.verificar_backup            # el más nuevo
    .venv/Scripts/python.exe -m tools.ops.verificar_backup --archivo backups/x.dump
    .venv/Scripts/python.exe -m tools.ops.verificar_backup --conservar  # no borra la copia

Devuelve 0 si el backup es restaurable y tiene datos; 1 si algo falla. Sirve
para un cron: si empieza a fallar, el backup dejó de servir y hay que saberlo
ANTES de necesitarlo.
"""

from __future__ import annotations

import argparse
import os
import subprocess
import sys
import time
from pathlib import Path

from dotenv import load_dotenv

RAIZ = Path(__file__).resolve().parents[2]
sys.path.insert(0, str(RAIZ))

BIN = Path(r"C:\Program Files\PostgreSQL\18\bin")
DB_TEMP = "alpha_bot_verificacion_backup"

# Lo que un backup sano tiene que contener. Si el dump restaura pero le faltan
# estas tablas, restauró algo que NO sirve para levantar el bot — que es
# exactamente el escenario contra el que este script defiende.
TABLAS_ESPERADAS = ["candles", "trend_trades", "trend_snapshots", "trend_signals"]

# Tablas que además deben tener FILAS. Un esquema vacío restaura sin error y no
# sirve para nada; `candles` es la que alimenta la señal del bot.
TABLAS_CON_DATOS = ["candles"]


def _entorno() -> dict:
    load_dotenv(RAIZ / ".env")
    pw = os.environ.get("POSTGRES_PASSWORD")
    if not pw:
        print("ERROR: falta POSTGRES_PASSWORD en .env")
        sys.exit(1)
    return {**os.environ, "PGPASSWORD": pw}


def _correr(cmd: list[str], env: dict, permitir_fallo: bool = False):
    r = subprocess.run(cmd, env=env, capture_output=True, text=True)
    if r.returncode != 0 and not permitir_fallo:
        print(f"  FALLO: {' '.join(str(c) for c in cmd[:3])}...")
        print("  " + (r.stderr or "").strip()[:400])
    return r


def _consultar(sql: str, env: dict) -> str:
    r = _correr([str(BIN / "psql"), "-U", "postgres", "-d", DB_TEMP,
                 "-tAc", sql], env, permitir_fallo=True)
    return (r.stdout or "").strip()


def ultimo_backup() -> Path | None:
    archivos = sorted((RAIZ / "backups").glob("*.dump"),
                      key=lambda p: p.stat().st_mtime, reverse=True)
    return archivos[0] if archivos else None


def verificar(archivo: Path, conservar: bool = False) -> bool:
    env = _entorno()
    mb = archivo.stat().st_size / 1e6
    print("=" * 70)
    print("  VERIFICACIÓN DE BACKUP — restauración real, no un chequeo de tamaño")
    print("=" * 70)
    print(f"  Archivo: {archivo.name}  ({mb:.1f} MB)")
    print(f"  Destino: base temporal `{DB_TEMP}` (se borra al terminar)\n")

    if mb < 1:
        print("  RECHAZADO: el archivo pesa menos de 1 MB. Un dump sano de este")
        print("  proyecto pesa decenas. Probablemente esté truncado.")
        return False

    # Una corrida anterior interrumpida pudo dejar la base colgada.
    _correr([str(BIN / "dropdb"), "-U", "postgres", "--if-exists", DB_TEMP],
            env, permitir_fallo=True)

    print("  [1/4] Creando base temporal...")
    if _correr([str(BIN / "createdb"), "-U", "postgres", DB_TEMP], env).returncode != 0:
        return False

    print("  [2/4] Restaurando (esto tarda)...")
    t0 = time.time()
    # --no-owner y --no-privileges: el dump viene del VPS, donde los roles se
    # llaman distinto. Sin esto, pg_restore falla por permisos en cosas que no
    # importan para verificar que los DATOS están.
    r = _correr([str(BIN / "pg_restore"), "-U", "postgres", "-d", DB_TEMP,
                 "--no-owner", "--no-privileges", str(archivo)],
                env, permitir_fallo=True)
    tardó = time.time() - t0
    if r.returncode != 0:
        # pg_restore devuelve != 0 por warnings benignos (extensiones, roles).
        # Lo que decide no es su código de salida: es si las tablas están.
        print(f"      pg_restore terminó con avisos ({tardó:.0f}s) — se verifica igual")
    else:
        print(f"      restaurado en {tardó:.0f}s")

    print("  [3/4] Verificando el esquema...")
    ok = True
    presentes = _consultar(
        "SELECT tablename FROM pg_tables WHERE schemaname='public'", env).split("\n")
    presentes = [t.strip() for t in presentes if t.strip()]
    print(f"      {len(presentes)} tablas en el dump")
    for t in TABLAS_ESPERADAS:
        if t in presentes:
            print(f"      OK   {t}")
        else:
            print(f"      FALTA {t}  <-- el bot no podría arrancar contra este backup")
            ok = False

    print("  [4/4] Verificando que haya datos...")
    for t in TABLAS_CON_DATOS:
        if t not in presentes:
            continue
        n = _consultar(f"SELECT count(*) FROM {t}", env)
        try:
            filas = int(n)
        except ValueError:
            filas = 0
        if filas > 0:
            rango = _consultar(
                f"SELECT min(timestamp)::date || ' -> ' || max(timestamp)::date FROM {t}",
                env)
            print(f"      OK   {t}: {filas:,} filas  ({rango})")
        else:
            print(f"      VACÍA {t}  <-- restauró el esquema pero no los datos")
            ok = False

    if conservar:
        print(f"\n  Base temporal CONSERVADA: {DB_TEMP} (borrala a mano cuando termines)")
    else:
        _correr([str(BIN / "dropdb"), "-U", "postgres", "--if-exists", DB_TEMP],
                env, permitir_fallo=True)
        print("\n  Base temporal borrada.")

    print("=" * 70)
    if ok:
        print("  VEREDICTO: el backup SIRVE. Restaura y tiene datos.")
    else:
        print("  VEREDICTO: el backup NO SIRVE. Ver los FALTA/VACÍA de arriba.")
    print("=" * 70)
    return ok


def main() -> int:
    ap = argparse.ArgumentParser(description="Verifica que un backup se pueda restaurar")
    ap.add_argument("--archivo", help="ruta al .dump (por defecto, el más nuevo)")
    ap.add_argument("--conservar", action="store_true",
                    help="no borrar la base temporal al terminar")
    args = ap.parse_args()

    archivo = Path(args.archivo) if args.archivo else ultimo_backup()
    if not archivo or not archivo.exists():
        print("ERROR: no encontré ningún backup .dump en backups/")
        return 1

    return 0 if verificar(archivo, args.conservar) else 1


if __name__ == "__main__":
    sys.exit(main())
