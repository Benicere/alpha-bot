"""
ALT-03 — Basis trade con trimestrales expirados de Binance (BTC y ETH).

Para cada contrato trimestral USDT-M expirado (2022-2026):
  1. Baja sus klines diarios de Binance Vision (archivos mensuales).
  2. Toma el primer día operable con ~90 días a vencimiento.
  3. Base de entrada = futuro/spot - 1 (spot proxy: perp de la DB, supuesto
     anotado en REGISTRO.md — el perp clava al spot por el anclaje del funding).
  4. Resultado del cash-and-carry a vencimiento = base - costos (la
     convergencia es mecánica, el retorno queda fijado al entrar).

Costos: entrada spot 0.10%+0.02% + futuro 0.05%+0.02%; salida solo spot
0.10%+0.02% (el futuro expira solo) = 0.31% total por trimestre.

Uso:
  .venv/Scripts/python.exe Alternativas/03_basis_trade/backtest_basis.py
"""

from __future__ import annotations

import asyncio
import csv
import io
import sys
import zipfile
from datetime import datetime, timedelta, UTC
from pathlib import Path

if sys.platform == "win32":
    asyncio.set_event_loop_policy(asyncio.WindowsSelectorEventLoopPolicy())

sys.path.insert(0, str(Path(__file__).resolve().parents[2]))

import aiohttp
import pandas as pd

from src.config import load_config
from src import db

BASE_URL = "https://data.binance.vision/data/futures/um/monthly/klines"
TOTAL_COST = 0.0031  # 0.31% por trimestre (ver docstring)
ENTRY_DAYS = 90      # entrar ~90 dias antes del vencimiento

# Vencimientos trimestrales de Binance 2022-2026 (ultimo viernes de mar/jun/sep/dic)
EXPIRIES = [
    "220325", "220624", "220930", "221230",
    "230331", "230630", "230929", "231229",
    "240329", "240628", "240927", "241227",
    "250328", "250627", "250926", "251226",
    "260327",
]
ASSETS = ["BTC", "ETH"]


def _months_for(expiry: str) -> list[str]:
    """Meses YYYY-MM que cubren los ~4 meses previos al vencimiento."""
    exp = datetime.strptime(expiry, "%y%m%d")
    months = []
    for back in range(4, -1, -1):
        m = exp.month - back
        y = exp.year
        while m <= 0:
            m += 12
            y -= 1
        months.append(f"{y}-{m:02d}")
    return months


async def _fetch_contract_closes(session, contract: str) -> pd.Series | None:
    """Serie de closes diarios del contrato (index = fecha UTC)."""
    expiry = contract.split("_")[1]
    rows = {}
    for month in _months_for(expiry):
        url = f"{BASE_URL}/{contract}/1d/{contract}-1d-{month}.zip"
        try:
            async with session.get(url, timeout=aiohttp.ClientTimeout(total=60)) as r:
                if r.status == 404:
                    continue
                r.raise_for_status()
                payload = await r.read()
        except Exception:
            continue
        with zipfile.ZipFile(io.BytesIO(payload)) as zf:
            with zf.open(zf.namelist()[0]) as f:
                reader = csv.reader(io.TextIOWrapper(f, encoding="utf-8"))
                for row in reader:
                    if not row or not row[0].replace(".", "").isdigit():
                        continue  # header
                    ts = int(row[0])
                    if ts > 10**15:
                        ts //= 1000  # microsegundos -> ms
                    d = datetime.fromtimestamp(ts / 1000, tz=UTC).date()
                    rows[d] = float(row[4])
    if not rows:
        return None
    s = pd.Series(rows).sort_index()
    return s


async def _load_spot_proxy() -> dict[str, pd.Series]:
    cfg = load_config()
    await db.init_pool(cfg)
    try:
        out = {}
        for asset in ASSETS:
            rows = await db.fetch_all(
                "SELECT timestamp, close FROM candles WHERE timeframe='1h' "
                "AND symbol=%s AND EXTRACT(hour FROM timestamp AT TIME ZONE 'UTC')=0 "
                "ORDER BY timestamp",
                (f"{asset}/USDT:USDT",),
            )
            df = pd.DataFrame(rows)
            df["d"] = pd.to_datetime(df["timestamp"], utc=True).dt.date
            out[asset] = df.set_index("d")["close"].astype(float)
        return out
    finally:
        await db.close_pool()


async def main():
    spot = await _load_spot_proxy()
    results = []
    async with aiohttp.ClientSession() as session:
        for asset in ASSETS:
            for expiry in EXPIRIES:
                contract = f"{asset}USDT_{expiry}"
                fut = await _fetch_contract_closes(session, contract)
                if fut is None or len(fut) < 30:
                    continue
                exp_date = datetime.strptime(expiry, "%y%m%d").date()
                entry_target = exp_date - timedelta(days=ENTRY_DAYS)
                candidates = [d for d in fut.index if d >= entry_target]
                if not candidates:
                    continue
                entry = candidates[0]
                if entry not in spot[asset].index:
                    continue
                days = (exp_date - entry).days
                if days < 30:
                    continue
                basis = fut.loc[entry] / spot[asset].loc[entry] - 1.0
                net = basis - TOTAL_COST
                apy = net * 365 / days
                results.append({
                    "contract": contract, "entry": entry, "days": days,
                    "basis_pct": basis * 100, "net_pct": net * 100,
                    "apy_pct": apy * 100,
                })
                print(f"{contract}: entrada {entry} ({days}d) | base {basis*100:5.2f}% "
                      f"| neto {net*100:5.2f}% | APY {apy*100:6.2f}%", flush=True)

    df = pd.DataFrame(results)
    out = Path(__file__).parent / "basis_results.csv"
    df.to_csv(out, index=False)
    print(f"\nGuardado: {out} ({len(df)} trimestres)")
    if len(df):
        med = df["apy_pct"].median()
        neg = (df["net_pct"] < 0).sum()
        avail = (df["apy_pct"] >= 8).mean() * 100
        print(f"APY mediano: {med:.2f}% | trimestres netos negativos: {neg}/{len(df)}")
        print(f"Trimestres con base >=8% anualizada disponible: {avail:.0f}% (criterio: >=50%)")
        ok = med >= 8 and neg == 0 and avail >= 50
        print(f"VEREDICTO PRELIMINAR: {'PASA' if ok else 'MUERTO'}")


if __name__ == "__main__":
    asyncio.run(main())
