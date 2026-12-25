"""
AFUERA / PARES — definiciones y matematica del spread.

## La lista de pares se define ACA, por logica economica, ANTES de backtestear

Es la regla que separa arbitraje estadistico de mineria de datos. Si uno elige
los pares despues de ver cuales funcionaron, el backtest no mide reversion:
mide su propia capacidad de mirar el pasado. Cada par de abajo tiene escrita la
razon por la que DEBERIA revertir, y esa razon no menciona ningun retorno.

El resultado que se reporta es el del CONJUNTO. El mejor par de una lista de 40
siempre se ve bien; eso no es un hallazgo, es aritmetica.

## Sesgo de supervivencia (declarado)

Las acciones de la lista son sobrevivientes: KO, PG, JPM siguen cotizando en
2026. WBA no — salio de bolsa en 2025 y Yahoo ya no la sirve, asi que el par
CVS/WBA quedo afuera por imposibilidad, no por eleccion. El sesgo existe y
empuja los resultados HACIA ARRIBA. Se compensa parcialmente incluyendo a
proposito pares donde la relacion se rompio y las dos patas siguen vivas
(IBM/INTC, AMD/NVDA, F/GM).
"""

from __future__ import annotations

import numpy as np
import pandas as pd

# (A, B, familia, por que deberia revertir)
PARES = [
    # --- ETFs sobre lo mismo o casi -------------------------------------
    ("SPY", "IVV",  "indices",  "el MISMO indice S&P500 de dos emisores; el spread es puro ruido"),
    ("SPY", "QQQ",  "indices",  "S&P500 vs Nasdaq100: 100 de las 500 son las mismas empresas"),
    ("SPY", "IWM",  "indices",  "grandes vs chicas de EE.UU.: mismo ciclo economico, distinta beta"),
    # --- metales --------------------------------------------------------
    ("GLD", "SLV",  "metales",  "ratio oro/plata: dos metales monetarios, ratio con siglos de historia"),
    ("GDX", "GLD",  "metales",  "mineras de oro vs oro: el margen de la minera es el precio menos su costo"),
    ("NEM", "AEM",  "metales",  "dos mineras de oro grandes: mismo insumo, mismo producto"),
    # --- energia --------------------------------------------------------
    ("XLE", "USO",  "energia",  "petroleras vs petroleo: sus ganancias derivan del crudo"),
    ("XOM", "CVX",  "energia",  "las dos supermajors integradas de EE.UU."),
    ("COP", "SLB",  "energia",  "productor vs servicios de campo: comparten el ciclo de inversion"),
    ("XLE", "XLB",  "energia",  "energia vs materiales: los dos sectores de materia prima"),
    # --- paises ---------------------------------------------------------
    ("EWA", "EWC",  "paises",   "Australia y Canada: dos economias exportadoras de materias primas"),
    ("EWJ", "EFA",  "paises",   "Japon es ~20% del indice de desarrollados que es EFA"),
    ("EWZ", "EWW",  "paises",   "Brasil y Mexico: las dos grandes de LatAm, mismo flujo emergente"),
    # --- bonos por duracion ---------------------------------------------
    ("TLT", "IEF",  "bonos",    "curva del Tesoro: 20a+ vs 7-10a, el mismo emisor a distinto plazo"),
    ("IEF", "SHY",  "bonos",    "curva corta: 7-10a vs 1-3a, mismo emisor"),
    ("TLT", "SHY",  "bonos",    "la curva entera: el extremo largo contra el corto"),
    # --- credito --------------------------------------------------------
    ("LQD", "HYG",  "credito",  "grado de inversion vs alto rendimiento: la prima de credito"),
    ("HYG", "TLT",  "credito",  "credito corporativo vs Tesoro: el spread de credito puro"),
    # --- sectores -------------------------------------------------------
    ("XLF", "XLI",  "sectores", "financieras vs industriales: dos ciclicas del mismo ciclo"),
    ("XLP", "XLY",  "sectores", "defensivo vs ciclico: la rotacion clasica risk-on/risk-off"),
    ("XLU", "TLT",  "sectores", "utilities vs bonos largos: los dos son duracion, cotizan contra la tasa"),
    # --- acciones del mismo sector --------------------------------------
    ("KO",  "PEP",  "acciones", "el par canonico: duopolio de bebidas, mismos insumos y canales"),
    ("KO",  "PG",   "acciones", "dos consumo masivo defensivo de EE.UU."),
    ("HD",  "LOW",  "acciones", "duopolio de mejoras del hogar: mismo mercado, mismos clientes"),
    ("JPM", "GS",   "acciones", "dos bancos de inversion de EE.UU., misma regulacion y ciclo"),
    ("BAC", "WFC",  "acciones", "dos bancos comerciales grandes de EE.UU."),
    ("MRK", "PFE",  "acciones", "dos farmaceuticas grandes: mismo ciclo de patentes y regulador"),
    ("UNH", "CI",   "acciones", "dos aseguradoras de salud de EE.UU."),
    ("VZ",  "T",    "acciones", "duopolio de telecomunicaciones de EE.UU."),
    ("HD",  "WMT",  "acciones", "dos minoristas grandes de EE.UU."),
    ("CAT", "MMM",  "acciones", "dos industriales diversificadas de EE.UU."),
    ("IBM", "INTC", "acciones", "tecnologicas legacy — A PROPOSITO: la relacion se rompio"),
    ("MCD", "YUM",  "acciones", "dos cadenas de comida rapida globales"),
    ("SO",  "DUK",  "acciones", "dos utilities reguladas del sureste de EE.UU."),
    ("UPS", "FDX",  "acciones", "duopolio de logistica: mismo volumen de paquetes"),
    ("MA",  "V",    "acciones", "duopolio de redes de pago: negocio casi identico"),
    ("F",   "GM",   "acciones", "las dos automotrices de Detroit"),
    ("TGT", "WMT",  "acciones", "dos minoristas de descuento de EE.UU."),
    ("AMD", "NVDA", "acciones", "disenadoras de chips — A PROPOSITO: divergencia brutal"),
    ("DAL", "LUV",  "acciones", "dos aerolineas de EE.UU.: mismo combustible, misma demanda"),
]

TICKERS = sorted({t for a, b, *_ in PARES for t in (a, b)})

# El par que NO es reversion sino carry: estructura temporal del crudo.
# USO sigue el contrato mas cercano, USL promedia 12 meses. Cuando la curva
# esta en contango el cercano se renueva perdiendo y el largo mucho menos.
TERM_STRUCTURE = ("USO", "USL")


def nombre(p) -> str:
    return f"{p[0]}/{p[1]}"


# ---------------------------------------------------------------------------
# Matematica del spread
# ---------------------------------------------------------------------------

def log_ratio(pa: pd.Series, pb: pd.Series) -> pd.Series:
    """Spread 1:1 en logaritmos. log(A)-log(B) = log(A/B)."""
    return np.log(pa) - np.log(pb)


def beta_rodante(pa: pd.Series, pb: pd.Series, w: int) -> pd.Series:
    """
    Beta de la regresion de log(A) contra log(B) sobre la ventana rodante que
    TERMINA en t (incluye t, nunca el futuro). Cov/Var es la formula cerrada de
    OLS con constante para una sola variable explicativa.
    """
    la, lb = np.log(pa), np.log(pb)
    cov = la.rolling(w).cov(lb)
    var = lb.rolling(w).var()
    return cov / var.replace(0.0, np.nan)


def spread_hedgeado(pa: pd.Series, pb: pd.Series, w: int):
    """Devuelve (spread, beta). spread_t = log(A_t) - beta_t*log(B_t)."""
    b = beta_rodante(pa, pb, w)
    return np.log(pa) - b * np.log(pb), b


def zscore(s: pd.Series, w: int) -> pd.Series:
    """Z rodante. La media y el desvio usan SOLO la ventana que termina en t."""
    mu = s.rolling(w).mean()
    sd = s.rolling(w).std()
    return (s - mu) / sd.replace(0.0, np.nan)


# ---------------------------------------------------------------------------
# Diagnostico estadistico (sin statsmodels)
# ---------------------------------------------------------------------------

def _ols(y: np.ndarray, X: np.ndarray):
    """Devuelve (coeficientes, errores estandar). X ya incluye la constante."""
    beta, *_ = np.linalg.lstsq(X, y, rcond=None)
    resid = y - X @ beta
    n, k = X.shape
    if n <= k:
        return beta, np.full(k, np.nan)
    s2 = float(resid @ resid) / (n - k)
    xtx_inv = np.linalg.pinv(X.T @ X)
    se = np.sqrt(np.maximum(np.diag(xtx_inv) * s2, 0.0))
    return beta, se


def adf(serie: pd.Series, lags: int = 1) -> float:
    """
    Estadistico t de Dickey-Fuller aumentado con constante.

    Regresion:  dy_t = a + g*y_{t-1} + sum_i d_i*dy_{t-i} + e
    Devuelve el t de g. Mas negativo = mas evidencia de estacionariedad.
    Valores criticos (constante, N grande): 1% -3,43 | 5% -2,86 | 10% -2,57.

    Implementado a mano porque statsmodels no esta disponible. Se valida en
    `check_pares.py` contra series simuladas de parametro conocido.
    """
    y = serie.dropna().values.astype(float)
    if len(y) < lags + 40:
        return np.nan
    dy = np.diff(y)
    n = len(dy) - lags
    if n < 20:
        return np.nan
    cols = [np.ones(n), y[lags:-1]]
    for i in range(1, lags + 1):
        cols.append(dy[lags - i:len(dy) - i])
    X = np.column_stack(cols)
    yy = dy[lags:]
    beta, se = _ols(yy, X)
    if not np.isfinite(se[1]) or se[1] == 0:
        return np.nan
    return float(beta[1] / se[1])


def half_life(serie: pd.Series) -> float:
    """
    Cuantos dias tarda el spread en recorrer la mitad del camino de vuelta.

    Ajusta el AR(1)  ds_t = a + lam*s_{t-1} + e  y devuelve -ln(2)/lam.
    Si lam >= 0 la serie no revierte (camina o explota) -> inf.

    Es EL numero que decide si la familia tiene negocio: si la vida media es de
    meses no hay frecuencia, y si es de dias los costos se comen el spread.
    """
    y = serie.dropna().values.astype(float)
    if len(y) < 60:
        return np.nan
    dy = np.diff(y)
    X = np.column_stack([np.ones(len(dy)), y[:-1]])
    beta, _ = _ols(dy, X)
    lam = beta[1]
    if lam >= 0 or not np.isfinite(lam):
        return np.inf
    return float(-np.log(2.0) / lam)


def engle_granger(pa: pd.Series, pb: pd.Series, lags: int = 1) -> dict:
    """
    Cointegracion a la Engle-Granger: regresar log(A) sobre log(B) y testear si
    el residuo es estacionario.

    OJO: calculado sobre TODA la muestra esto es look-ahead si se usa para
    ELEGIR pares. Aca se reporta como diagnostico descriptivo, y aparte se corre
    la version honesta (testear en la primera mitad, operar la segunda).
    Valores criticos de EG con 2 variables: 1% -3,90 | 5% -3,34 | 10% -3,04.
    """
    la, lb = np.log(pa).values, np.log(pb).values
    X = np.column_stack([np.ones(len(lb)), lb])
    beta, _ = _ols(la, X)
    resid = pd.Series(la - X @ beta, index=pa.index)
    return {"beta_eg": float(beta[1]), "adf_eg": adf(resid, lags),
            "hl_eg": half_life(resid)}
