"""
Sync databases between local and VPS.

Pulls VPS data to local and pushes local data to VPS,
keeping both databases in sync. Uses timestamps to avoid
duplicating data.

Usage:
    .venv/Scripts/python.exe scripts/sync_db.py          # Full sync both directions
    .venv/Scripts/python.exe scripts/sync_db.py --pull    # Only pull VPS -> local
    .venv/Scripts/python.exe scripts/sync_db.py --push    # Only push local -> VPS

Requires SSH tunnel active (port 5433 -> VPS:5432).
"""

import argparse
import os
import sys
from pathlib import Path

import psycopg
from dotenv import load_dotenv
from psycopg.types.json import Jsonb
from datetime import datetime

# Load password from project .env (never hardcode credentials in source)
PROJECT_ROOT = Path(__file__).resolve().parent.parent
load_dotenv(PROJECT_ROOT / ".env")

_PG_PASSWORD = os.getenv("POSTGRES_PASSWORD", "")
if not _PG_PASSWORD:
    sys.exit("ERROR: POSTGRES_PASSWORD not set in .env — cannot continue.")

LOCAL = f"host=localhost port=5432 dbname=alpha_bot user=postgres password={_PG_PASSWORD}"
VPS = f"host=localhost port=5433 dbname=alpha_bot user=postgres password={_PG_PASSWORD}"

# Tables to sync and their timestamp column for dedup
# Order matters: signals before trades (foreign key dependency)
SYNC_TABLES = [
    ("funding_rates",       {"ts_col": "timestamp",   "id_col": "id"}),
    ("candles",             {"ts_col": "timestamp",   "id_col": "id"}),
    ("open_interest",       {"ts_col": "timestamp",   "id_col": "id"}),
    ("liquidations",        {"ts_col": "timestamp",   "id_col": "id"}),
    ("signals",             {"ts_col": "timestamp",   "id_col": "id"}),
    ("trades",              {"ts_col": "entry_time",  "id_col": "id"}),
    ("portfolio_snapshots", {"ts_col": "timestamp",   "id_col": None}),
    ("signal_rankings",     {"ts_col": "timestamp",   "id_col": "id"}),
]


def get_columns(conn, table):
    """Get column names and types for a table."""
    with conn.cursor() as cur:
        cur.execute(
            "SELECT column_name, data_type FROM information_schema.columns "
            "WHERE table_name = %s AND table_schema = 'public' "
            "ORDER BY ordinal_position",
            (table,),
        )
        return [(r[0], r[1]) for r in cur.fetchall()]


def get_max_ts(conn, table, ts_col):
    """Get the latest timestamp in a table."""
    with conn.cursor() as cur:
        cur.execute(f"SELECT MAX({ts_col}) FROM {table}")
        result = cur.fetchone()[0]
        return result


def sync_table(src_conn, dst_conn, table, cfg, direction_label):
    """Sync rows from src to dst that dst doesn't have yet."""
    ts_col = cfg["ts_col"]
    id_col = cfg["id_col"]

    # Get what dst already has
    dst_max_ts = get_max_ts(dst_conn, table, ts_col)

    # Get new rows from src
    if dst_max_ts:
        with src_conn.cursor() as cur:
            cur.execute(f"SELECT * FROM {table} WHERE {ts_col} > %s ORDER BY {ts_col}", (dst_max_ts,))
            rows = cur.fetchall()
    else:
        with src_conn.cursor() as cur:
            cur.execute(f"SELECT * FROM {table} ORDER BY {ts_col}")
            rows = cur.fetchall()

    if not rows:
        print(f"  {table}: already in sync")
        return 0

    # Get column names and types (excluding id if auto-generated)
    col_info = get_columns(src_conn, table)
    columns = [c[0] for c in col_info]
    col_types = {c[0]: c[1] for c in col_info}

    # Insert into dst, skip id column to let dst generate its own
    if id_col:
        insert_cols = [c for c in columns if c != id_col]
        col_indices = [columns.index(c) for c in insert_cols]
    else:
        insert_cols = columns
        col_indices = list(range(len(columns)))

    placeholders = ", ".join(["%s"] * len(insert_cols))
    col_list = ", ".join(insert_cols)

    inserted = 0
    with dst_conn.cursor() as cur:
        for row in rows:
            values = []
            for idx, col_name in zip(col_indices, insert_cols):
                val = row[idx]
                # Wrap dicts in Jsonb for jsonb columns
                if isinstance(val, dict):
                    val = Jsonb(val)
                # Nullify foreign keys that won't match across DBs
                if col_name == "signal_id" and val is not None:
                    val = None
                values.append(val)
            try:
                cur.execute(
                    f"INSERT INTO {table} ({col_list}) VALUES ({placeholders}) "
                    f"ON CONFLICT DO NOTHING",
                    tuple(values),
                )
                if cur.rowcount > 0:
                    inserted += 1
            except Exception as e:
                print(f"  {table}: skip row — {e}")
                dst_conn.rollback()
                continue
    dst_conn.commit()

    # Fix sequence if we inserted with explicit IDs
    if id_col and inserted > 0:
        with dst_conn.cursor() as cur:
            cur.execute(
                f"SELECT setval('{table}_{id_col}_seq', "
                f"(SELECT COALESCE(MAX({id_col}), 1) FROM {table}))"
            )
        dst_conn.commit()

    print(f"  {table}: {inserted} new rows ({direction_label})")
    return inserted


def sync_live_prices(src_conn, dst_conn, direction_label):
    """Sync live_prices via full UPSERT (no timestamp — small table, always overwrite)."""
    with src_conn.cursor() as cur:
        cur.execute("SELECT symbol, price, updated_at FROM live_prices")
        rows = cur.fetchall()

    if not rows:
        print("  live_prices: empty on source")
        return

    with dst_conn.cursor() as cur:
        for symbol, price, updated_at in rows:
            cur.execute(
                """INSERT INTO live_prices (symbol, price, updated_at)
                   VALUES (%s, %s, %s)
                   ON CONFLICT (symbol) DO UPDATE
                   SET price = EXCLUDED.price, updated_at = EXCLUDED.updated_at""",
                (symbol, price, updated_at),
            )
    dst_conn.commit()
    print(f"  live_prices: {len(rows)} rows upserted ({direction_label})")


def _sanity_check_endpoints(local_conn, vps_conn):
    """Verify local and VPS connections are pointing to different DB clusters.

    Without this, running sync while the SSH tunnel is down (or pointing to the
    wrong host) could cause the script to copy a DB onto itself or onto the wrong
    target. We compare system_identifier — a cluster-unique id — and bail out if
    they match.
    """
    with local_conn.cursor() as cur:
        cur.execute("SELECT system_identifier FROM pg_control_system()")
        local_id = cur.fetchone()[0]
    with vps_conn.cursor() as cur:
        cur.execute("SELECT system_identifier FROM pg_control_system()")
        vps_id = cur.fetchone()[0]
    if local_id == vps_id:
        raise RuntimeError(
            "Sanity check failed: local and VPS connections point to the same Postgres "
            "cluster. Is the SSH tunnel (port 5433) actually reaching the VPS? Aborting "
            "to avoid data corruption."
        )


def run_sync(pull=True, push=True):
    print(f"[{datetime.now().strftime('%H:%M:%S')}] Starting DB sync...")

    try:
        local_conn = psycopg.connect(LOCAL)
    except Exception as e:
        print(f"ERROR: Cannot connect to local DB (port 5432): {e}")
        return

    try:
        vps_conn = psycopg.connect(VPS)
    except Exception:
        print("ERROR: Cannot connect to VPS DB (port 5433). Is the SSH tunnel running?")
        print("  Start it: powershell -File scripts/vps_tunnel.ps1")
        local_conn.close()
        return

    try:
        _sanity_check_endpoints(local_conn, vps_conn)
    except RuntimeError as e:
        print(f"ERROR: {e}")
        local_conn.close()
        vps_conn.close()
        return

    total = 0

    if pull:
        print("\n--- PULL: VPS -> Local ---")
        for table, cfg in SYNC_TABLES:
            try:
                total += sync_table(vps_conn, local_conn, table, cfg, "VPS->Local")
            except Exception as e:
                print(f"  {table}: ERROR — {e}")
        try:
            sync_live_prices(vps_conn, local_conn, "VPS->Local")
        except Exception as e:
            print(f"  live_prices: ERROR — {e}")

    if push:
        print("\n--- PUSH: Local -> VPS ---")
        for table, cfg in SYNC_TABLES:
            try:
                total += sync_table(local_conn, vps_conn, table, cfg, "Local->VPS")
            except Exception as e:
                print(f"  {table}: ERROR — {e}")

    local_conn.close()
    vps_conn.close()

    print(f"\n[{datetime.now().strftime('%H:%M:%S')}] Sync complete. {total} total rows synced.")


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description="Sync local <-> VPS databases")
    parser.add_argument("--pull", action="store_true", help="Only pull VPS -> Local")
    parser.add_argument("--push", action="store_true", help="Only push Local -> VPS")
    args = parser.parse_args()

    if args.pull:
        run_sync(pull=True, push=False)
    elif args.push:
        run_sync(pull=False, push=True)
    else:
        run_sync(pull=True, push=True)
