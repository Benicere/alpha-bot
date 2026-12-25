"""
Bloque 8 - El ultimo ataque: ¿cuanto de esto es UNA trayectoria con suerte?

Los escenarios del bloque 7 le restan a BTC un lastre constante. Eso baja la
pendiente pero deja intacta la FORMA: sigue habiendo tendencias largas y limpias
que un seguidor de tendencia cosecha. La objecion de verdad es otra: BTC tuvo UN
camino, y el trend following vive de que ese camino tenga tramos largos en la
misma direccion. Si el camino hubiera sido igual de volatil pero mas picado, el
trend se llena de latigazos y no cosecha nada.

  A) BOOTSTRAP DE LA TRAYECTORIA. Se re-arma el precio de BTC pegando bloques
     de 63 ruedas sorteados de su propia historia. Mantiene la volatilidad, las
     colas gordas y el rendimiento medio, pero cambia el ORDEN. Sobre cada
     camino sintetico se corre el trend y se mide la ventaja sobre el 60/40
     real. Si la ventaja sobrevive en la mayoria de los caminos, es la mecanica;
     si solo existe en el camino que efectivamente paso, fue suerte.
     (Limite declarado: barajar destruye la correlacion real cripto-acciones, que
     de todos modos es baja, y destruye parte de la autocorrelacion de la que
     vive el trend, asi que este test es CONSERVADOR: castiga al trend.)

  B) CONTRA OTRAS VARAS PASIVAS. El ataque que mato al candidato de la ronda
     anterior no fue el 60/40 sino "tener SPY y oro y no hacer nada". Hay que
     repetirlo, agregando la vara mas dura de todas: 60/40 con un pedazo de BTC
     comprado y quieto.

  C) ¿SE PODIA OPERAR? En 2014-2016 cripto se operaba en la era Mt.Gox. Se
     repite todo empezando en 2017 y con costos de cripto al quintuple.

Correr: .venv/Scripts/python.exe -m afuera.agentes.cripto_mas_trad.ataque_final
"""

from __future__ import annotations

import sys
import warnings
from pathlib import Path

import numpy as np
import pandas as pd

ROOT = Path(__file__).resolve().parents[3]
sys.path.insert(0, str(ROOT))

from afuera import mecanicas as M
from afuera.datos import cargar
from afuera.agentes.cripto_mas_trad import motor
from afuera.agentes.cripto_mas_trad.ataques import rets_de, vara, a_igual_riesgo
from afuera.agentes.cripto_mas_trad.ataques3 import mezcla_dos_cajas
from afuera.agentes.cripto_mas_trad.correccion import caja_cripto

warnings.filterwarnings("ignore")
SALIDA = Path(__file__).resolve().parent
TRAD = ["SPY", "EFA", "IEF", "TLT", "GLD", "DBC"]


# ------------------------------------------------------------------ A -------
def bloque_bootstrap_trayectoria(close: pd.DataFrame, n_runs: int = 300,
                                 bloque: int = 63, seed: int = 11) -> pd.DataFrame:
    px_btc = cargar({"BTC-USD": "BTC-USD"})["BTC-USD"]
    r_btc = px_btc.pct_change().dropna().values
    rv = vara(close)
    n = len(px_btc)
    rng = np.random.default_rng(seed)
    m_v = motor.metricas_de_retornos(rv)
    filas = []
    nb = int(np.ceil(n / bloque))
    for k in range(n_runs):
        starts = rng.integers(0, len(r_btc) - bloque, size=nb)
        rr = np.concatenate([r_btc[s:s + bloque] for s in starts])[:n - 1]
        precio = pd.Series(np.concatenate([[1.0], np.cumprod(1 + rr)]),
                           index=px_btc.index)
        p = precio.to_frame("BTC-USD")
        curva, _ = motor.simular(p, M.trend(p, 200), vol_target=0.30,
                                 trading_days=365, costos=motor.COSTO_CRIPTO)
        c = curva.reindex(rv.index.union(curva.index)).ffill().reindex(rv.index)
        rc = c.pct_change()
        rc.iloc[0] = 0.0
        rc = rc.dropna()
        idx = rv.index.intersection(rc.index)
        fila = {"run": k,
                "cagr_btc_sintetico": float(precio.iloc[-1] ** (365 / (precio.index[-1] - precio.index[0]).days) - 1),
                "cagr_trend_cripto": motor.metricas_de_retornos(rc.loc[idx])["cagr"]}
        for w in (0.20, 0.30, 0.40):
            m = a_igual_riesgo(mezcla_dos_cajas(rv.loc[idx], rc.loc[idx], w),
                               rv.loc[idx])
            fila[f"ventaja_w{int(w*100)}"] = (m["cagr"] - m_v["cagr"]) * 100
        # la vara pasiva mas dura, sobre el mismo camino sintetico
        cl = close.copy()
        cl["BTC-USD"] = precio.reindex(close.index).ffill()
        m_p = a_igual_riesgo(rets_de(cl, M.pesos_fijos(
            cl, {"SPY": 0.54, "TLT": 0.36, "BTC-USD": 0.10}), rebalance=21), rv)
        fila["ventaja_10pct_btc_comprado"] = (m_p["cagr"] - m_v["cagr"]) * 100
        filas.append(fila)
    return pd.DataFrame(filas)


# ------------------------------------------------------------------ B -------
def bloque_varas_pasivas(close: pd.DataFrame, rc: pd.Series) -> pd.DataFrame:
    rv = vara(close)
    idx = rv.index.intersection(rc.index)
    varas = {
        "60/40 (SPY+TLT)": rv,
        "SPY solo": rets_de(close, M.pesos_fijos(close, {"SPY": 1.0}), rebalance=21),
        "SPY+GLD 50/50": rets_de(close, M.pesos_fijos(close, {"SPY": 0.5, "GLD": 0.5}),
                                 rebalance=21),
        "60/40 + 10% BTC comprado": rets_de(close, M.pesos_fijos(
            close, {"SPY": 0.54, "TLT": 0.36, "BTC-USD": 0.10}), rebalance=21),
        "60/40 + 20% BTC comprado": rets_de(close, M.pesos_fijos(
            close, {"SPY": 0.48, "TLT": 0.32, "BTC-USD": 0.20}), rebalance=21),
        "hold BTC solo": close["BTC-USD"].pct_change().dropna(),
    }
    activas = {f"60/40 + {int(w*100)}% trend-cripto":
               mezcla_dos_cajas(rv.loc[idx], rc.loc[idx], w) for w in (0.2, 0.3, 0.4)}
    filas = []
    for nombre, r in {**varas, **activas}.items():
        m = a_igual_riesgo(r.loc[idx], rv.loc[idx])
        m_sb = a_igual_riesgo(r.loc[idx].loc["2022":], rv.loc[idx].loc["2022":])
        filas.append({"cartera": nombre, "factor": m["factor"], "cagr_ir": m["cagr"],
                      "sharpe": m["sharpe"], "max_dd": m["max_dd"],
                      "cagr_ir_2022_26": m_sb["cagr"]})
    return pd.DataFrame(filas)


# ------------------------------------------------------------------ C -------
def bloque_operable(close: pd.DataFrame) -> pd.DataFrame:
    """Desde 2017 (post Mt.Gox) y con costos de cripto al quintuple."""
    filas = []
    for desde, et in (("2014-09-17", "todo"), ("2017-01-01", "desde 2017")):
        cl = close.loc[desde:]
        rv = vara(cl)
        for mult, etc in ((1, "costo x1"), (5, "costo x5")):
            px = cargar({"BTC-USD": "BTC-USD"}).loc[desde:]
            curva, _ = motor.simular(px, M.trend(px, 200), vol_target=0.30,
                                     trading_days=365,
                                     costos=motor.COSTO_CRIPTO * mult)
            c = curva.reindex(rv.index.union(curva.index)).ffill().reindex(rv.index)
            rc = c.pct_change()
            rc.iloc[0] = 0.0
            rc = rc.dropna()
            idx = rv.index.intersection(rc.index)
            m_v = motor.metricas_de_retornos(rv.loc[idx])
            for w in (0.20, 0.30):
                m = a_igual_riesgo(mezcla_dos_cajas(rv.loc[idx], rc.loc[idx], w),
                                   rv.loc[idx])
                filas.append({"periodo": et, "costos": etc, "w": w,
                              "cagr_ir": m["cagr"], "sharpe": m["sharpe"],
                              "cagr_6040": m_v["cagr"],
                              "ventaja_pp": (m["cagr"] - m_v["cagr"]) * 100})
    return pd.DataFrame(filas)


def main() -> int:
    close = cargar({t: t for t in ["BTC-USD"] + TRAD})
    rc = caja_cripto(["BTC-USD"], close.index)

    print("=" * 100)
    print("  A) BOOTSTRAP DE LA TRAYECTORIA DE BTC (300 caminos sinteticos)")
    print("=" * 100)
    a = bloque_bootstrap_trayectoria(close)
    a.to_csv(SALIDA / "final_a_bootstrap_trayectoria.csv", index=False)
    cols = ["cagr_btc_sintetico", "cagr_trend_cripto", "ventaja_w20", "ventaja_w30",
            "ventaja_w40", "ventaja_10pct_btc_comprado"]
    res = a[cols].describe(percentiles=[.05, .25, .5, .75, .95]).T
    print(res.round(2).to_string())
    print("\n     P(la ventaja sobre el 60/40 sea POSITIVA) en caminos sinteticos:")
    for c in ("ventaja_w20", "ventaja_w30", "ventaja_w40",
              "ventaja_10pct_btc_comprado"):
        print(f"       {c:30s} {(a[c] > 0).mean():.1%}   "
              f"(mediana {a[c].median():+.2f} pp)")

    print("\n" + "=" * 100)
    print("  B) CONTRA LAS VARAS PASIVAS DURAS (a igual riesgo)")
    print("=" * 100)
    b = bloque_varas_pasivas(close, rc)
    b.to_csv(SALIDA / "final_b_varas.csv", index=False)
    v = b.copy()
    for c in ("cagr_ir", "max_dd", "cagr_ir_2022_26"):
        v[c] = (v[c] * 100).round(2)
    print(v.round(2).sort_values("cagr_ir", ascending=False).to_string(index=False))

    print("\n" + "=" * 100)
    print("  C) ¿SE PODIA OPERAR? desde 2017 y con costos de cripto al quintuple")
    print("=" * 100)
    c = bloque_operable(close)
    c.to_csv(SALIDA / "final_c_operable.csv", index=False)
    v = c.copy()
    for col in ("cagr_ir", "cagr_6040"):
        v[col] = (v[col] * 100).round(2)
    print(v.round(2).to_string(index=False))
    return 0


if __name__ == "__main__":
    sys.exit(main())
