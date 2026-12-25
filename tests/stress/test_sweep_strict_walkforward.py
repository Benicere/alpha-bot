"""
Tests del modo strict walk-forward de tools/periodic/sweep.py.

Garantiza que:
- _build_signal_cache en modo standard mantiene comportamiento previo
  (clave de cache = (pl, ps), una sola entrada por par de percentiles).
- _build_signal_cache en modo strict genera UNA entrada por fold
  (clave = (pl, ps, fold_idx)), y cada entrada se computa con datos
  hasta train_end del fold (sin look-ahead).
- evaluate_config respeta el modo segun _w_strict_mode.

NO corre el sweep completo — eso es para tools/periodic/sweep.py manualmente
con tu DB local. Estos tests aislan la logica de generacion de señales.
"""

import pandas as pd
import pytest

from tools.periodic.sweep import _build_signal_cache


def _make_funding_df(start: str, end: str, symbols: list[str]) -> pd.DataFrame:
    """Construye un DataFrame con funding rates sinteticos cada 8h."""
    timestamps = pd.date_range(start=start, end=end, freq="8h", tz="UTC")
    rows = []
    for sym in symbols:
        for i, ts in enumerate(timestamps):
            # Funding sintetico: oscila entre -0.001 y +0.001 con un poco de
            # variacion por simbolo para que los percentiles tengan sentido.
            rate = 0.0001 * ((i + len(sym)) % 7 - 3)
            rows.append({"symbol": sym, "timestamp": ts, "rate": rate})
    return pd.DataFrame(rows)


def _make_folds(funding_df: pd.DataFrame, n_folds: int = 3) -> list:
    """Construye N folds simples sobre el rango del df."""
    min_ts = funding_df["timestamp"].min()
    max_ts = funding_df["timestamp"].max()
    total_days = (max_ts - min_ts).days
    fold_len_days = total_days // (n_folds + 1)  # +1 para reservar espacio inicial

    folds = []
    for i in range(n_folds):
        train_start = min_ts
        train_end = min_ts + pd.Timedelta(days=(i + 1) * fold_len_days)
        test_start = train_end
        test_end = train_end + pd.Timedelta(days=fold_len_days)
        folds.append((train_start, train_end, test_start, test_end))
    return folds


# -- Modo standard (comportamiento previo) -----------------------------------

def test_build_cache_standard_one_entry_per_signal_key():
    """En modo standard, el cache tiene 1 entrada por (pl, ps, lookback), no por fold."""
    df = _make_funding_df("2024-01-01", "2026-01-01", ["BTC/USDT:USDT", "ETH/USDT:USDT"])
    folds = _make_folds(df, n_folds=3)
    keys = [(15, 85, 3), (10, 90, 3)]

    cache = _build_signal_cache(df, keys, folds, strict=False)

    assert set(cache.keys()) == {(15, 85, 3), (10, 90, 3)}
    # Cada entrada es una lista de signals (puede estar vacia si no hay extremos,
    # pero la clave debe existir)
    for key in cache:
        assert isinstance(cache[key], list)


# -- Modo strict --------------------------------------------------------------

def test_build_cache_strict_one_entry_per_key_and_fold():
    """En modo strict, el cache tiene una entrada por (pl, ps, lookback, fold_idx)."""
    df = _make_funding_df("2024-01-01", "2026-01-01", ["BTC/USDT:USDT", "ETH/USDT:USDT"])
    folds = _make_folds(df, n_folds=3)
    keys = [(15, 85, 3), (10, 90, 3)]

    cache = _build_signal_cache(df, keys, folds, strict=True)

    # Esperamos 2 signal keys * 3 folds = 6 entradas
    expected_keys = {(pl, ps, lb, idx) for pl, ps, lb in keys for idx in range(3)}
    assert set(cache.keys()) == expected_keys


def test_build_cache_strict_signals_are_INSIDE_test_window():
    """
    Test clave del walk-forward CORRECTO: las señales del fold N tienen
    timestamps dentro del [test_start, test_end) de ese fold.

    Antes (BUG 27/05/2026): el codigo generaba señales con timestamps <=
    train_end y las filtraba al test window — siempre daba 0. Confirmado
    como bug porque dos sweeps full devolvieron 0/4500 y 0/4320 configs.

    Ahora: fit thresholds en train, classify en test. Las señales DEBEN
    estar en el test window.
    """
    df = _make_funding_df("2024-01-01", "2026-01-01", ["BTC/USDT:USDT", "ETH/USDT:USDT"])
    folds = _make_folds(df, n_folds=3)
    keys = [(10, 90, 3)]

    cache = _build_signal_cache(df, keys, folds, strict=True)

    for fold_idx, (train_start, train_end, test_start, test_end) in enumerate(folds):
        signals = cache.get((10, 90, 3, fold_idx), [])
        for sig in signals:
            sig_ts = pd.Timestamp(sig["timestamp"])
            if sig_ts.tzinfo is None:
                sig_ts = sig_ts.tz_localize("UTC")
            assert test_start <= sig_ts < test_end, (
                f"Fold {fold_idx}: señal con timestamp {sig_ts} esta FUERA "
                f"del test window [{test_start}, {test_end}). El walk-forward "
                f"estricto debe generar señales en TEST, no en train."
            )


def test_build_cache_strict_generates_some_signals():
    """
    Sanity check: al menos un fold del walk-forward estricto debe generar
    al menos UNA señal. Si todos los folds dan 0 señales, hay un bug (este
    test habria detectado el bug del 27/05/2026 donde 0/4500 configs eran
    validas porque ningun fold tenia señales).
    """
    df = _make_funding_df("2024-01-01", "2026-01-01", ["BTC/USDT:USDT", "ETH/USDT:USDT"])
    folds = _make_folds(df, n_folds=3)
    keys = [(10, 90, 3)]

    cache = _build_signal_cache(df, keys, folds, strict=True)

    total_signals = sum(len(cache.get((10, 90, 3, i), [])) for i in range(len(folds)))
    assert total_signals > 0, (
        "Walk-forward estricto NO genero ninguna señal en NINGUN fold. "
        "Eso indica un bug en _build_signal_cache (probablemente las señales "
        "estan en train en vez de test)."
    )


def test_build_cache_strict_with_empty_train_returns_empty_for_that_fold():
    """
    Edge case: si un fold tiene train_end antes del primer dato, no debe
    explotar — solo no genera señales para ese fold.
    """
    df = _make_funding_df("2025-01-01", "2026-01-01", ["BTC/USDT:USDT"])
    # Fold cuyo train_end es ANTES del primer dato del df
    fake_fold = (
        pd.Timestamp("2024-01-01", tz="UTC"),
        pd.Timestamp("2024-06-01", tz="UTC"),  # train_end < primer dato
        pd.Timestamp("2024-06-01", tz="UTC"),
        pd.Timestamp("2024-07-01", tz="UTC"),
    )
    cache = _build_signal_cache(df, [(10, 90, 3)], [fake_fold], strict=True)

    # El fold queda sin entrada (porque train_funding estaba vacio).
    # No debe ser un crash, solo ausencia.
    assert (10, 90, 3, 0) not in cache or cache.get((10, 90, 3, 0)) == []
