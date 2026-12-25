"""
La foto de datos de la maqueta (la constante DATOS de alpha-bot-reino.html).

La maqueta no lee la base en vivo: trae una foto fechada. Este script la saca de
la base del VPS, por el túnel (localhost:5433), y la escribe en el HTML. Sólo lee
la base: no toca el bot ni el experimento.

Qué va en la foto: el último capital de las seis carteras (con sus aciertos y la
vara de "decir siempre lo mismo", como en el tablero), las comparaciones "5 contra
1" y "6 contra 5" desde que arrancó la más nueva, la formación de cada día (los
pesos de cada decisión), los cierres de BTC del último mes y las consultas a
internet de la última decisión de la cartera 1.

Uso (con el túnel levantado):
  .venv/Scripts/python.exe -m tools.reino.foto_datos            # escribe en el HTML del Escritorio
  .venv/Scripts/python.exe -m tools.reino.foto_datos --json x   # sólo guarda la foto en x
"""

from __future__ import annotations

import argparse
import json
import re
import subprocess
import sys
from datetime import date, datetime
from pathlib import Path
from zoneinfo import ZoneInfo

import psycopg
from dotenv import dotenv_values

from src.config import PROJECT_ROOT, load_config
from src.llm_trader.core import CLAVES as ACTIVOS
from src.llm_trader.core import VARIANTES as ORDEN

HTML = Path.home() / "Desktop" / "alpha-bot-reino.html"
ART = ZoneInfo("America/Argentina/Buenos_Aires")


def _clave() -> str:
    clave = dotenv_values(PROJECT_ROOT / ".env").get("GRAFANA_PG_PASSWORD")
    if not clave:
        raise SystemExit("Falta GRAFANA_PG_PASSWORD en el .env")
    return clave


def _contar_tests() -> int | None:
    """Cuántos tests tiene la suite, contando también los e2e (pytest --co, sin correrlos)."""
    r = subprocess.run([sys.executable, "-m", "pytest", "--co", "-q", "-m", "e2e or not e2e"],
                       cwd=PROJECT_ROOT, capture_output=True, text=True)
    m = re.search(r"(\d+) tests? collected", r.stdout)
    return int(m.group(1)) if m else None


def _f(x, n=2):
    return round(float(x), n) if x is not None else None


def sacar_foto(con: psycopg.Connection) -> dict:
    def q(sql, *p):
        return con.execute(sql, p).fetchall()

    def uno(sql, *p):
        return con.execute(sql, p).fetchone()

    carteras: dict[str, dict] = {}
    for v, eq, exp, caida in q("""SELECT DISTINCT ON (s.variante) s.variante, s.equity, s.exposicion_pct, m.caida
        FROM llm_snapshots s JOIN (SELECT variante, MAX(caida_pct) caida FROM llm_snapshots GROUP BY variante) m
        USING (variante) ORDER BY s.variante, s.timestamp DESC"""):
        carteras[v] = {"eq": _f(eq), "ret": _f((float(eq) / 1000 - 1) * 100), "caida": _f(caida, 1),
                       "inv": round(float(exp)) if exp is not None else None}
    for v, d in q("SELECT variante, MIN(dia) FROM llm_decisiones WHERE estado = 'ok' GROUP BY variante"):
        carteras.setdefault(v, {})["inicio"] = d.isoformat()

    # Aciertos de "sube mañana" y la vara (decir siempre lo mismo), como el tablero
    for v, total, bien, sub, brier in q("""SELECT variante, COUNT(*) FILTER (WHERE prob_sube <> 0.5),
          COUNT(*) FILTER (WHERE prob_sube <> 0.5 AND (prob_sube > 0.5) = subio),
          COUNT(*) FILTER (WHERE prob_sube <> 0.5 AND subio),
          AVG(POWER(prob_sube - CASE WHEN subio THEN 1 ELSE 0 END, 2))
        FROM llm_predicciones WHERE resuelta_at IS NOT NULL GROUP BY variante"""):
        if total and v in carteras:
            carteras[v].update(acierto=round(100 * bien / total), vara=round(100 * max(sub, total - sub) / total),
                               n_pred=total, brier=_f(brier, 3))

    ap = carteras.get("deepseek_apalancado")
    if ap and ap.get("inv") is not None:
        ap["intereses"] = _f(uno("SELECT COALESCE(SUM(usd), 0) FROM llm_intereses WHERE variante = 'deepseek_apalancado'")[0])
        ap["liquidaciones"] = uno("SELECT COUNT(*) FROM llm_decisiones WHERE variante = 'deepseek_apalancado' "
                                  "AND estado = 'liquidacion'")[0]
        ap["veces"] = _f(ap["inv"] / 100)
        ap["margen"] = round(100 / ap["veces"]) if ap["veces"] else None

    def desde(nueva, vieja):
        """Resultado de cada una desde el primer snapshot de la más nueva (como los gráficos del tablero)."""
        t0 = uno("SELECT MIN(timestamp) FROM llm_snapshots WHERE variante = %s", nueva)[0]
        out = {}
        if t0 is None:          # la más nueva todavía no tiene ningún snapshot
            return out
        for v in (nueva, vieja):
            e0 = uno("SELECT equity FROM llm_snapshots WHERE variante = %s AND timestamp >= %s "
                     "ORDER BY timestamp LIMIT 1", v, t0)
            e1 = uno("SELECT equity FROM llm_snapshots WHERE variante = %s ORDER BY timestamp DESC LIMIT 1", v)
            if e0 and e1:
                out[v] = _f((float(e1[0]) / float(e0[0]) - 1) * 100)
        return out

    # La formación de cada día: si una cartera no decidió ese día, conserva sus pesos anteriores
    filas = q("""SELECT dia, variante, pesos, resumen, costo_usd, jsonb_array_length(consultas), rondas, duracion_s
        FROM llm_decisiones WHERE estado = 'ok' ORDER BY dia, variante""")
    ultimo: dict[str, dict] = {}
    dias = []
    for d in sorted({r[0] for r in filas}):
        del_dia = {r[1]: r for r in filas if r[0] == d}
        dia = {"dia": d.isoformat(), "pesos": {}, "res": {}, "costo": {}, "q": {}, "rondas": {}, "seg": {}}
        for v in ORDEN:
            if v in del_dia:
                _, _, p, resumen, c, cons, rd, dur = del_dia[v]
                if p:
                    ultimo[v] = {k: round(float(p.get(k, 0)), 4) for k in ACTIVOS}
                dia["res"][v], dia["costo"][v], dia["q"][v] = resumen or "", _f(c, 4), cons or 0
                dia["rondas"][v], dia["seg"][v] = rd, _f(dur, 0)
            if v in ultimo:
                dia["pesos"][v] = ultimo[v]
        dia["res"].setdefault("comprar_y_esperar", "Compra los siete activos en partes iguales y no los toca nunca más.")
        dias.append(dia)

    ahora = datetime.now(ART)
    pred = uno("""SELECT COUNT(*), COUNT(*) FILTER (WHERE resuelta_at IS NOT NULL),
        COUNT(*) FILTER (WHERE variante = 'deepseek_internet'),
        COUNT(*) FILTER (WHERE variante = 'deepseek_internet' AND resuelta_at IS NOT NULL) FROM llm_predicciones""")
    velas = q("""SELECT d, (array_agg(open ORDER BY timestamp))[1], (array_agg(close ORDER BY timestamp DESC))[1]
        FROM (SELECT timestamp, open, close, (timestamp AT TIME ZONE 'UTC')::date d FROM candles
              WHERE symbol = 'BTC/USDT:USDT' AND timeframe = '1h' AND timestamp > now() - interval '31 days') c
        GROUP BY d ORDER BY d""")
    ordenes, comisiones = uno("SELECT COUNT(*), COALESCE(SUM(costo_usd), 0) FROM llm_trades")
    commits = subprocess.run(["git", "-C", str(PROJECT_ROOT), "rev-list", "--count", "HEAD"],
                             capture_output=True, text=True).stdout.strip()
    return {
        "foto": ahora.strftime("%d/%m/%Y %H:%M") + " ART",
        "arranque": "2026-11-02",
        "veredicto": "2027-05-01",
        "carteras": carteras,
        "comp": {"c5": desde("deepseek_cortos", "deepseek_internet"),
                 "c6": desde("deepseek_apalancado", "deepseek_cortos")},
        "gasto": _f(uno("SELECT COALESCE(SUM(costo_usd), 0) FROM llm_decisiones WHERE dia >= %s",
                        date(ahora.year, ahora.month, 1))[0]),
        "tope": load_config()["llm_trader"]["tope_mensual_usd"],
        "saldo": _f(uno("SELECT saldo_usd FROM llm_decisiones WHERE saldo_usd IS NOT NULL "
                        "ORDER BY timestamp DESC LIMIT 1")[0]),
        "ordenes": ordenes,
        "comisiones": _f(comisiones),
        "alertas": uno("SELECT COUNT(*) FROM healthcheck_alerts WHERE alerted_at > now() - interval '24 hours'")[0],
        "pred": {"total": pred[0], "resueltas": pred[1], "t1": pred[2], "r1": pred[3]},
        # Nombres cortos: los que usa la tabla de la maqueta.
        "n": {corto: uno(f"SELECT COUNT(*) FROM {tabla}")[0]  # noqa: S608 (nombres fijos)
              for corto, tabla in (("velas", "candles"), ("funding", "funding_rates"),
                                   ("oi", "open_interest"), ("liq", "liquidations"),
                                   ("slo", "slo_samples"))},
        "tests": _contar_tests(),
        "commits": int(commits or 0),
        "dias": dias,
        "velas": [{"d": d.isoformat(), "o": _f(o, 1), "c": _f(c, 1)} for d, o, c in velas],
        "consultas": uno("SELECT consultas FROM llm_decisiones WHERE variante = 'deepseek_internet' "
                         "AND estado = 'ok' ORDER BY dia DESC LIMIT 1")[0] or [],
    }


def escribir_en_html(foto: dict, html: Path = HTML) -> None:
    """Reemplaza la línea de DATOS. Si no la encuentra una sola vez, no toca nada."""
    lineas = html.read_text(encoding="utf-8").split("\n")
    idx = [i for i, linea in enumerate(lineas) if linea.startswith("<script>const DATOS=")]
    if len(idx) != 1:
        raise SystemExit(f"Esperaba una sola línea de DATOS en {html} y encontré {len(idx)}: no toco nada.")
    # "<" va escapado: hay texto que viene de internet (lo que buscó y leyó la cartera 1)
    # y un "</script>" adentro cerraría el bloque y dejaría correr lo que siga.
    datos = json.dumps(foto, ensure_ascii=False, separators=(",", ":")).replace("<", r"\u003c")
    lineas[idx[0]] = "<script>const DATOS=" + datos + ";</script>"
    html.write_text("\n".join(lineas), encoding="utf-8", newline="")


def main() -> None:
    ap = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    ap.add_argument("--json", type=Path, help="sólo guardar la foto en este archivo, sin tocar el HTML")
    a = ap.parse_args()
    with psycopg.connect(host="localhost", port=5433, user="postgres", password=_clave(), dbname="alpha_bot") as con:
        foto = sacar_foto(con)
    if a.json:
        a.json.write_text(json.dumps(foto, ensure_ascii=False, indent=1), encoding="utf-8")
        print(f"Foto guardada en {a.json}")
    else:
        escribir_en_html(foto)
        print(f"Foto del {foto['foto']} escrita en {HTML}: {len(foto['dias'])} días, {len(foto['carteras'])} carteras.")


if __name__ == "__main__":
    main()
