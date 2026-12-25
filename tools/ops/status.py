"""
Status consolidado del bot — una sola pantalla con todo lo que importa.

Reemplaza el ritual de mirar 5 lugares distintos (systemctl + journalctl + DB +
ss -tnp + stat) cuando querés saber "¿esta bien el bot?". Imprime todo en una
pantalla legible.

Usage (desde el VPS o local con tunel SSH):
    .venv/Scripts/python.exe -m tools.ops.status
    .venv/Scripts/python.exe -m tools.ops.status --json   # output JSON para scripts

Por qué existe:
Durante el incidente del collector zombie del 27/05/2026, reconstruir el estado
real del bot llevó 15+ comandos distintos. Si este script hubiera existido, una
sola ejecución habría mostrado "open_interest desactualizado hace 42 días".

Una sección por estrategia (06/09/2026):
El script nació con la estrategia de funding y leía `trades`, `frozen_pairs` y
`circuit_breaker_state` incondicionalmente. Cuando esas tablas se archivaron al
migrar a trend following, el comando entero crasheaba con UndefinedTable — una
herramienta de diagnóstico que no arranca es peor que no tenerla, porque se
descubre justo cuando se la necesita.

Ahora cada estrategia tiene su bloque y se muestra el de la que está activa
según config (mismo patrón que `healthcheck.py`). Lo que es común a todas
—systemd, freshness de datos, alertas— se muestra siempre. Si una tabla de una
estrategia archivada no existe, su sección se saltea en vez de tumbar el
comando.
"""

from __future__ import annotations

import argparse
import asyncio
import json
import subprocess
import sys
from datetime import datetime, timedelta, UTC
from pathlib import Path

if __name__ == "__main__":
    sys.path.insert(0, str(Path(__file__).resolve().parents[2]))

from src.utils.compat import patch_event_loop  # noqa: E402
patch_event_loop()

from src import db  # noqa: E402
from src.config import load_config  # noqa: E402
from tools.ops._common import (  # noqa: E402
    color as _color,
    format_age as _format_age,
    check_mark as _check_mark,
    get_all_table_freshness,
)


async def collect_status(cfg: dict) -> dict:
    """Junta toda la info de estado. Devuelve dict que se puede imprimir o serializar."""
    await db.init_pool(cfg)

    status: dict = {
        "timestamp": datetime.now(UTC).isoformat(),
        "mode": "PAPER" if cfg["paper_trading"]["enabled"] else "LIVE",
    }

    # -- Comun a todas las estrategias --
    status["systemd"] = _get_systemd_status()

    # -- Especifico de la estrategia activa --
    # Igual que healthcheck.py: se pregunta al config cual corre. Si manana hay
    # otra estrategia, se agrega su bloque aca y no se toca nada mas.
    status["strategy"] = _active_strategy(cfg)
    status["data_freshness"] = await _get_data_freshness(status["strategy"])
    if status["strategy"] == "llm":
        status["llm"] = await _get_llm_state(cfg)
    elif status["strategy"] == "trend":
        status["trend"] = await _get_trend_state(cfg)
    elif status["strategy"] == "carry":
        status["carry"] = await _get_carry_state(cfg)
    else:
        status["funding"] = await _get_funding_state(cfg)

    # -- Healthcheck alerts pendientes --
    status["recent_alerts"] = await _get_recent_alerts()

    await db.close_pool()
    return status


def _active_strategy(cfg: dict) -> str:
    """Cual de las estrategias esta activa, segun config."""
    if cfg.get("llm_trader", {}).get("enabled", False):
        return "llm"
    if cfg.get("trend", {}).get("enabled", False):
        return "trend"
    if cfg.get("carry", {}).get("enabled", False):
        return "carry"
    return "funding"


def _get_systemd_status() -> dict:
    try:
        result = subprocess.run(
            ["systemctl", "is-active", "alpha-bot"],
            capture_output=True, text=True, timeout=3,
        )
        active = result.stdout.strip() == "active"
        # Uptime: cuando arranco el servicio
        uptime_result = subprocess.run(
            ["systemctl", "show", "alpha-bot", "--property=ActiveEnterTimestamp"],
            capture_output=True, text=True, timeout=3,
        )
        uptime_line = uptime_result.stdout.strip().split("=", 1)
        uptime = uptime_line[1] if len(uptime_line) > 1 else "unknown"
        return {"active": active, "since": uptime}
    except Exception as e:
        return {"active": None, "error": str(e)}


# Que tablas le importan a cada estrategia. Sin esto el status pinta en rojo
# `signal_rankings` vacia — que es lo correcto y esperado, porque es de la
# estrategia de funding archivada. Una alarma que siempre esta encendida
# entrena a ignorarla, que es como se pierden 42 dias sin ver un collector caido.
_TABLAS_POR_ESTRATEGIA = {
    # El trader DeepSeek no lee estas tablas (sus precios los pide en vivo), pero
    # el collector sigue corriendo dentro de su proceso: si se atrasan, algo murió.
    "llm":     ["candles", "open_interest"],
    "trend":   ["candles", "open_interest"],
    "carry":   ["funding_rates", "candles", "open_interest"],
    "funding": ["funding_rates", "open_interest", "candles", "signal_rankings"],
}


async def _get_data_freshness(estrategia: str = "funding") -> dict:
    """Ultimo INSERT por tabla critica PARA LA ESTRATEGIA ACTIVA."""
    relevantes = _TABLAS_POR_ESTRATEGIA.get(estrategia,
                                            _TABLAS_POR_ESTRATEGIA["funding"])
    all_fresh = await get_all_table_freshness()
    result = {}
    all_fresh = {t: f for t, f in all_fresh.items() if t in relevantes}
    for tbl, f in all_fresh.items():
        if f.is_empty:
            result[tbl] = {"last": None, "age": None}
        else:
            result[tbl] = {
                "last": f.last_insert.isoformat(),
                "age_seconds": int(f.age.total_seconds()),
                "age_human": f.age_human,
            }
    return result


async def _get_trend_state(cfg: dict) -> dict:
    """
    Estado del trend following: equity, exposicion, senal y ultima decision.

    Lee el equity de `trend_snapshots` en vez de recalcularlo. El snapshot ya lo
    calculo el bot con precios reales de mercado; recalcularlo aca con otra
    formula es exactamente el bug de contabilidad que tuvo el carry, donde el
    equity mostrado (+$3.86) se despego del real (+$0.03). Una sola fuente de verdad.
    """
    is_paper = cfg["paper_trading"]["enabled"]
    initial = cfg["paper_trading"]["initial_balance"]

    snap = await db.fetch_one(
        "SELECT timestamp, equity, cash, invested_usd, exposure_pct, peak_equity, "
        "drawdown_pct, vol_scale, realized_vol, signals "
        "FROM trend_snapshots WHERE is_paper = %s ORDER BY timestamp DESC LIMIT 1",
        (is_paper,),
    )
    decision = await db.fetch_one(
        "SELECT timestamp, signals, vol_scale, realized_vol, n_orders, reason "
        "FROM trend_signals WHERE is_paper = %s ORDER BY timestamp DESC LIMIT 1",
        (is_paper,),
    )
    ordenes = await db.fetch_one(
        "SELECT COUNT(*) AS n, COALESCE(SUM(fee_usd), 0) AS fees "
        "FROM trend_trades WHERE is_paper = %s",
        (is_paper,),
    )
    hoy = datetime.now(UTC).replace(hour=0, minute=0, second=0, microsecond=0)
    hoy_row = await db.fetch_one(
        "SELECT COUNT(*) AS n FROM trend_trades WHERE is_paper = %s AND timestamp >= %s",
        (is_paper, hoy),
    )
    ultimas = await db.fetch_all(
        "SELECT timestamp, symbol, side, usd_amount, price "
        "FROM trend_trades WHERE is_paper = %s ORDER BY timestamp DESC LIMIT 5",
        (is_paper,),
    )

    equity = float(snap["equity"]) if snap else initial
    return {
        "initial_balance": initial,
        "equity": round(equity, 2),
        "pnl": round(equity - initial, 2),
        "pnl_pct": round((equity / initial - 1) * 100, 2) if initial else 0.0,
        "cash": round(float(snap["cash"]), 2) if snap else initial,
        "invested_usd": round(float(snap["invested_usd"]), 2) if snap else 0.0,
        "exposure_pct": round(float(snap["exposure_pct"]), 1) if snap else 0.0,
        "peak_equity": round(float(snap["peak_equity"]), 2) if snap else initial,
        "drawdown_pct": round(float(snap["drawdown_pct"]), 2) if snap else 0.0,
        "vol_scale": (round(float(snap["vol_scale"]), 3)
                      if snap and snap["vol_scale"] is not None else None),
        "realized_vol": (round(float(snap["realized_vol"]), 3)
                         if snap and snap["realized_vol"] is not None else None),
        "holdings": snap["signals"] if snap else None,
        "last_snapshot": snap["timestamp"].isoformat() if snap else None,
        "last_decision": {
            "when": decision["timestamp"].isoformat() if decision else None,
            "signals": decision["signals"] if decision else None,
            "n_orders": decision["n_orders"] if decision else None,
            "reason": decision["reason"] if decision else None,
        },
        "orders_total": ordenes["n"] if ordenes else 0,
        "fees_total": round(float(ordenes["fees"]), 2) if ordenes else 0.0,
        "orders_today": hoy_row["n"] if hoy_row else 0,
        "recent_orders": [
            {
                "when": r["timestamp"].isoformat(),
                "symbol": r["symbol"],
                "side": r["side"],
                "usd": round(float(r["usd_amount"]), 2),
                "price": float(r["price"]),
            }
            for r in ultimas
        ],
    }


async def _get_llm_state(cfg: dict) -> dict:
    """
    Estado del trader DeepSeek: si arrancó, cómo va cada cartera, y cuánto gastó.

    Igual que el trend, el capital sale del último snapshot y no se recalcula acá:
    una sola fuente de verdad. "Hay clave" se mira en el .env de la máquina donde
    corre este comando, que en el VPS es el mismo que lee el bot.
    """
    from src.llm_trader import ciclo, core
    from src.llm_trader.cerebro import leer_clave

    t0 = await ciclo.inicio_del_experimento()
    snaps = await db.fetch_all(
        "SELECT DISTINCT ON (variante) variante, timestamp, equity, caida_pct, "
        "exposicion_pct, tenencias FROM llm_snapshots ORDER BY variante, timestamp DESC")
    ultimas = await db.fetch_all(
        "SELECT DISTINCT ON (variante) variante, timestamp, estado, error, costo_usd, "
        "resumen FROM llm_decisiones ORDER BY variante, timestamp DESC")
    gasto = await ciclo.gasto_del_mes(datetime.now(UTC))
    saldo = await db.fetch_one(
        "SELECT saldo_usd, saldo_moneda FROM llm_decisiones WHERE saldo_usd IS NOT NULL "
        "ORDER BY timestamp DESC LIMIT 1")
    ordenes = await db.fetch_one(
        "SELECT COUNT(*) AS n, COALESCE(SUM(costo_usd), 0) AS c FROM llm_trades")

    inicial = cfg["paper_trading"]["initial_balance"]
    por_snap = {s["variante"]: s for s in snaps or []}
    por_dec = {d["variante"]: d for d in ultimas or []}
    carteras = {}
    for v in core.VARIANTES:
        s, d = por_snap.get(v), por_dec.get(v)
        equity = float(s["equity"]) if s else inicial
        carteras[v] = {
            "nombre": core.NOMBRES[v],
            "equity": round(equity, 2),
            "pnl_pct": round((equity / inicial - 1) * 100, 2),
            "caida_pct": round(float(s["caida_pct"]), 2) if s else 0.0,
            "invertido_pct": round(float(s["exposicion_pct"]), 1) if s else 0.0,
            "tenencias": s["tenencias"] if s else None,
            "ultima_decision": {
                "when": d["timestamp"].isoformat() if d else None,
                "estado": d["estado"] if d else None,
                "error": d["error"] if d else None,
                "resumen": d["resumen"] if d else None,
            },
        }
    return {
        "hay_clave": leer_clave() is not None,
        "inicio": t0.isoformat() if t0 else None,
        "carteras": carteras,
        "gasto_mes": round(gasto, 4),
        "tope_mes": float(cfg.get("llm_trader", {}).get("tope_mensual_usd", 5.0)),
        "saldo": float(saldo["saldo_usd"]) if saldo else None,
        "moneda": saldo["saldo_moneda"] if saldo else None,
        "ordenes": int(ordenes["n"]) if ordenes else 0,
        "comisiones": round(float(ordenes["c"]), 2) if ordenes else 0.0,
    }


async def _get_carry_state(cfg: dict) -> dict:
    """Estado del carry delta-neutral (apagado desde 07/08/2026; corre si se reactiva)."""
    is_paper = cfg["paper_trading"]["enabled"]
    initial = cfg["paper_trading"]["initial_balance"]

    snap = await db.fetch_one(
        "SELECT timestamp, equity, cash FROM carry_snapshots "
        "WHERE is_paper = %s ORDER BY timestamp DESC LIMIT 1",
        (is_paper,),
    )
    pos = await db.fetch_one(
        "SELECT symbol, entry_time, funding_settlements FROM carry_positions "
        "WHERE exit_time IS NULL AND is_paper = %s ORDER BY entry_time DESC LIMIT 1",
        (is_paper,),
    )
    equity = float(snap["equity"]) if snap else initial
    return {
        "initial_balance": initial,
        "equity": round(equity, 2),
        "pnl": round(equity - initial, 2),
        "cash": round(float(snap["cash"]), 2) if snap else initial,
        "last_snapshot": snap["timestamp"].isoformat() if snap else None,
        "open_position": {
            "symbol": pos["symbol"],
            "since": pos["entry_time"].isoformat(),
            "settlements": pos["funding_settlements"],
        } if pos else None,
    }


async def _get_funding_state(cfg: dict) -> dict:
    """
    Estado de la estrategia de funding (MUERTA desde 06/2026).

    Se conserva porque el bot sigue en el repo como referencia y queda en modo
    recolector con `max_open_positions: 0`. Sus tablas fueron archivadas con
    sufijo (`trades_42d`, `frozen_pairs_9d`, ...), asi que cada consulta va
    protegida: si la tabla ya no existe se anota en `unavailable` y se sigue,
    en vez de tumbar el comando entero como pasaba antes.
    """
    is_paper = cfg["paper_trading"]["enabled"]
    initial = cfg["paper_trading"]["initial_balance"]
    out: dict = {"initial_balance": initial, "unavailable": []}

    async def _try(clave, hacer):
        try:
            return await hacer()
        except Exception as e:
            out["unavailable"].append(f"{clave} ({type(e).__name__})")
            return None

    pnl_row = await _try("trades", lambda: db.fetch_one(
        "SELECT COALESCE(SUM(pnl_usd), 0) AS pnl FROM trades "
        "WHERE exit_time IS NOT NULL AND is_paper = %s", (is_paper,)))
    open_rows = await _try("trades", lambda: db.fetch_all(
        "SELECT symbol, side, entry_price, quantity, entry_time FROM trades "
        "WHERE exit_time IS NULL AND is_paper = %s ORDER BY entry_time",
        (is_paper,))) or []
    cb_row = await _try("circuit_breaker_state", lambda: db.fetch_one(
        "SELECT active_until, reason FROM circuit_breaker_state LIMIT 1"))
    frozen_rows = await _try("frozen_pairs", lambda: db.fetch_all(
        "SELECT symbol, frozen_at, consecutive_sl FROM frozen_pairs "
        "WHERE status = 'frozen'")) or []

    total_pnl = float(pnl_row["pnl"]) if pnl_row else 0.0
    reserved = sum(float(r["entry_price"]) * float(r["quantity"]) for r in open_rows)
    out.update({
        "total_pnl": round(total_pnl, 2),
        "cash": round(initial + total_pnl - reserved, 2),
        "equity_estimate": round(initial + total_pnl, 2),
        "open_positions": [
            {
                "symbol": r["symbol"],
                "side": r["side"],
                "entry_price": float(r["entry_price"]),
                "stake": round(float(r["entry_price"]) * float(r["quantity"]), 2),
                "hours_open": round(
                    (datetime.now(UTC) - r["entry_time"]).total_seconds() / 3600, 1),
            }
            for r in open_rows
        ],
        "circuit_breaker": {
            "active": cb_row is not None,
            "reason": cb_row["reason"] if cb_row else None,
        },
        "frozen_pairs": [
            {"symbol": r["symbol"], "consecutive_sl": r["consecutive_sl"],
             "days_frozen": (datetime.now(UTC) - r["frozen_at"]).days}
            for r in frozen_rows
        ],
    })
    return out


async def _get_recent_alerts() -> list[dict]:
    """Healthcheck alerts en las ultimas 24h."""
    try:
        rows = await db.fetch_all(
            "SELECT alert_key, alerted_at, details FROM healthcheck_alerts "
            "WHERE alerted_at >= NOW() - INTERVAL '24 hours' "
            "ORDER BY alerted_at DESC"
        )
        return [
            {
                "key": r["alert_key"],
                "when": r["alerted_at"].isoformat(),
                "details": r["details"],
            }
            for r in rows
        ]
    except Exception:
        # Tabla quizas no exista todavia (migracion no aplicada)
        return []


# -- Pretty printing ---------------------------------------------------------

# Umbrales para considerar una tabla "fresca" en el output visual de status.
# Si una tabla supera esto, se pinta de rojo. Estos NO son los umbrales del
# healthcheck (que son mas relajados) — aca solo definen el color del display.
_FRESHNESS_DISPLAY_THRESHOLDS_HOURS = {
    "funding_rates": 12,
    "open_interest": 0.5,
    "candles": 2,
    "signal_rankings": 2,
}

# Cuanto puede tardar el trend sin que sea sospechoso. Decide UNA vez por dia,
# asi que 26h da margen para el ciclo diario mas una demora; el snapshot en
# cambio se toma cada hora. Son umbrales de color, no de alerta (eso es
# healthcheck.py, que tiene los suyos).
_TREND_DECISION_MAX_HOURS = 26
_TREND_SNAPSHOT_MAX_HOURS = 3


def _print_status(s: dict) -> None:
    """Orquestador del pretty print. Cada sub-funcion imprime una seccion."""
    bar = "═" * 60
    print(bar)
    print(_color(f"  ALPHA BOT — STATUS @ {s['timestamp']}", "bold"))
    print(bar)
    _print_systemd_section(s)
    _print_data_freshness_section(s["data_freshness"])
    if s["strategy"] == "llm":
        _print_llm_section(s["llm"])
    elif s["strategy"] == "trend":
        _print_trend_section(s["trend"])
    elif s["strategy"] == "carry":
        _print_carry_section(s["carry"])
    else:
        _print_funding_section(s["funding"])
    _print_alerts_section(s["recent_alerts"])
    print(bar)


def _print_systemd_section(s: dict) -> None:
    sd = s["systemd"]
    active_str = _check_mark(sd.get("active", False))
    print(f"  Process: {active_str} alpha-bot.service ({sd.get('since', '?')})")
    print(f"  Mode:    {_color(s['mode'], 'cyan')}")
    print(f"  Estrategia: {_color(s['strategy'].upper(), 'cyan')}")
    print()


def _print_data_freshness_section(data_freshness: dict) -> None:
    print(_color("  Data freshness:", "bold"))
    for tbl, info in data_freshness.items():
        if info["last"] is None:
            print(f"    {_check_mark(False)} {tbl:18s} {_color('vacia', 'red')}")
            continue
        age_h = info["age_seconds"] / 3600
        ok = age_h <= _FRESHNESS_DISPLAY_THRESHOLDS_HOURS.get(tbl, 24)
        age_str = info["age_human"]
        clr = "green" if ok else "red"
        print(f"    {_check_mark(ok)} {tbl:18s} {_color(age_str, clr)}  (last: {info['last']})")
    print()


def _edad_horas(iso: str | None) -> float | None:
    """Horas transcurridas desde un timestamp ISO. None si no hay dato."""
    if not iso:
        return None
    return (datetime.now(UTC)
            - datetime.fromisoformat(iso)).total_seconds() / 3600


def _print_trend_section(t: dict) -> None:
    """Lo que importa del trend: cuanta plata hay, donde esta, y si decidio hoy."""
    print(_color("  Portfolio (trend following):", "bold"))
    print(f"    Inicial:     ${t['initial_balance']:>10,.2f}")
    pnl_clr = "green" if t["pnl"] >= 0 else "red"
    pnl_txt = _color(f"{t['pnl']:+,.2f} ({t['pnl_pct']:+.2f}%)", pnl_clr)
    print(f"    Equity:      ${t['equity']:>10,.2f}   {pnl_txt}")
    print(f"    Efectivo:    ${t['cash']:>10,.2f}")
    print(f"    Invertido:   ${t['invested_usd']:>10,.2f}   ({t['exposure_pct']:.1f}% del equity)")
    print(f"    Pico:        ${t['peak_equity']:>10,.2f}")

    # El trend tolera -25% por diseno (backtest MaxDD -25.4%). Los umbrales de
    # la estrategia de funding (8%/18%) NO aplican aca: pintarlos en rojo a la
    # mitad seria alarmar por algo que la estrategia espera.
    dd = t["drawdown_pct"]
    dd_color = "red" if dd > 25 else ("yellow" if dd > 15 else "green")
    print(f"    Caida:       {_color(f'{dd:>10.2f}%', dd_color)}   (tolera 25% por diseno)")
    print()

    if t["vol_scale"] is not None:
        vol_txt = f"{t['realized_vol']:.0%}" if t["realized_vol"] is not None else "?"
        print(f"    Exposicion objetivo: {t['vol_scale']:.0%}   "
              f"(vol medida {vol_txt} vs objetivo 30%)")
    print(f"    Tenencias:   {t['holdings'] or _color('todo en efectivo', 'dim')}")
    print()

    d = t["last_decision"]
    edad = _edad_horas(d["when"])
    ok = edad is not None and edad <= _TREND_DECISION_MAX_HOURS
    print(_color("  Ultima decision:", "bold"))
    if d["when"]:
        print(f"    {_check_mark(ok)} hace {_format_age(timedelta(hours=edad))}  ({d['when']})")
        print(f"       senal: {d['signals']}  |  ordenes: {d['n_orders']}")
        if d["reason"]:
            print(f"       {_color(d['reason'], 'dim')}")
    else:
        print(f"    {_check_mark(False)} {_color('NINGUNA decision registrada', 'red')}")

    edad_snap = _edad_horas(t["last_snapshot"])
    ok_snap = edad_snap is not None and edad_snap <= _TREND_SNAPSHOT_MAX_HOURS
    if edad_snap is not None:
        print(f"    {_check_mark(ok_snap)} ultimo snapshot hace "
              f"{_format_age(timedelta(hours=edad_snap))}")
    print()

    print(_color("  Ordenes:", "bold"))
    print(f"    Total: {t['orders_total']}   |   hoy: {t['orders_today']}   "
          f"|   fees acumulados: ${t['fees_total']:.2f}")
    for o in t["recent_orders"]:
        clr = "green" if o["side"] == "BUY" else "yellow"
        print(f"    └─ {o['when'][:16]}  {_color(o['side'], clr):5s} "
              f"{o['symbol']:16s} ${o['usd']:>8,.2f} @ ${o['price']:,.2f}")
    print()


def _print_llm_section(t: dict) -> None:
    """El experimento DeepSeek: si arrancó, las carteras y lo gastado."""
    print(_color(f"  Trader DeepSeek ({len(t['carteras'])} carteras de papel):", "bold"))
    if t["inicio"]:
        print(f"    {_check_mark(True)} en curso desde {t['inicio'][:10]}")
    elif t["hay_clave"]:
        print(f"    {_check_mark(False)} hay clave pero todavia no arranco "
              f"{_color('(ver la ultima decision de abajo)', 'dim')}")
    else:
        print(f"    {_color('… ESPERANDO LA CLAVE', 'yellow')}: falta DEEPSEEK_API_KEY en el .env")
    linea = f"    Gasto del mes: ${t['gasto_mes']:.2f} de ${t['tope_mes']:.2f}"
    if t["saldo"] is not None:
        linea += f"   |   saldo en DeepSeek: {t['saldo']:.2f} {t['moneda'] or ''}"
    print(linea)
    print(f"    Ordenes: {t['ordenes']}   |   comisiones: ${t['comisiones']:.2f}")
    print()
    for v, c in t["carteras"].items():
        pnl = _color(f"{c['pnl_pct']:+6.2f}%", "green" if c["pnl_pct"] >= 0 else "red")
        print(f"    {c['nombre']:30s} ${c['equity']:>9,.2f} {pnl}  "
              f"caida {c['caida_pct']:4.1f}%  invertido {c['invertido_pct']:3.0f}%")
        if c["tenencias"]:
            print(f"       {_color(c['tenencias'], 'dim')}")
        d = c["ultima_decision"]
        if d["when"]:
            edad = _edad_horas(d["when"])
            # Comprar y esperar decide una sola vez, al arrancar: medirle la edad
            # contra las 26 h la pintaba en rojo para siempre desde el día 2.
            vigente = v == "comprar_y_esperar" or (
                edad is not None and edad <= _TREND_DECISION_MAX_HOURS)
            ok = d["estado"] == "ok" and vigente
            extra = f" — {d['error']}" if d["error"] else ""
            print(f"       {_check_mark(ok)} ultima decision hace "
                  f"{_format_age(timedelta(hours=edad or 0))} ({d['estado']}){extra}")
    print()


def _print_carry_section(c: dict) -> None:
    print(_color("  Portfolio (carry delta-neutral):", "bold"))
    print(f"    Inicial:  ${c['initial_balance']:>10,.2f}")
    pnl_clr = "green" if c["pnl"] >= 0 else "red"
    pnl_txt = _color(f"{c['pnl']:+,.2f}", pnl_clr)
    print(f"    Equity:   ${c['equity']:>10,.2f}   {pnl_txt}")
    print(f"    Efectivo: ${c['cash']:>10,.2f}")
    pos = c["open_position"]
    if pos:
        print(f"    Posicion: {pos['symbol']} desde {pos['since'][:16]} "
              f"({pos['settlements']} settlements cobrados)")
    else:
        print(_color("    Posicion: ninguna", "dim"))
    print()


def _print_funding_section(f: dict) -> None:
    print(_color("  Portfolio (funding — estrategia archivada):", "bold"))
    if f["unavailable"]:
        print(_color(f"    Tablas no disponibles: {', '.join(sorted(set(f['unavailable'])))}",
                     "dim"))
        print(_color("    (esperable: se archivaron con sufijo al migrar a trend)", "dim"))
    print(f"    Inicial:     ${f['initial_balance']:>10,.2f}")
    print(f"    PnL total:   ${f['total_pnl']:>10,.2f}")
    print(f"    Equity est.: ${f['equity_estimate']:>10,.2f}")
    cb = f["circuit_breaker"]
    print(f"    Circuit breaker: "
          f"{_color('ACTIVO', 'red') if cb['active'] else _color('OK', 'green')}")
    if f["open_positions"]:
        print(_color(f"    Posiciones abiertas ({len(f['open_positions'])}):", "bold"))
        for p in f["open_positions"]:
            print(f"      └─ {p['symbol']:18s} {p['side']:5s} ${p['stake']:.2f} "
                  f"({p['hours_open']}h)")
    else:
        print(_color("    Posiciones abiertas: ninguna", "dim"))
    if f["frozen_pairs"]:
        for fp in f["frozen_pairs"]:
            print(f"      └─ FROZEN {fp['symbol']} ({fp['consecutive_sl']} SL, "
                  f"{fp['days_frozen']}d)")
    print()


def _print_alerts_section(alerts: list[dict]) -> None:
    if alerts:
        print(_color(f"  Healthcheck alerts (last 24h): {len(alerts)}", "yellow"))
        for a in alerts[:5]:
            print(f"    └─ [{a['when']}] {a['key']}: {a['details']}")
    else:
        print(_color("  Healthcheck alerts (last 24h): none", "dim"))


def main() -> int:
    # Mismo guard que healthcheck: consolas Windows cp1252 no codifican los
    # marcadores unicode y el print crasheaba. En el VPS (UTF-8) es no-op.
    if hasattr(sys.stdout, "reconfigure"):
        sys.stdout.reconfigure(errors="replace")

    parser = argparse.ArgumentParser(description="Alpha Bot consolidated status")
    parser.add_argument("--json", action="store_true", help="Output JSON instead of pretty print")
    args = parser.parse_args()

    cfg = load_config()
    status = asyncio.run(collect_status(cfg))

    if args.json:
        print(json.dumps(status, indent=2, default=str))
    else:
        _print_status(status)
    return 0


if __name__ == "__main__":
    sys.exit(main())
