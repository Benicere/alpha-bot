"""
Tests sobre tools/analysis/monte_carlo.py — funciones puras del Monte Carlo + Risk of Ruin.

La estrategia es testear las 4 funciones puras (sin DB, sin red) con arrays sinteticos
donde el resultado esperado es calculable a mano. Si estos tests fallan, todo lo que
imprime el reporte esta mal y las decisiones basadas en el script son invalidas.

Cubrimos casos limite (todos ceros, todos positivos, todos negativos) que validan que
la matematica subyacente es correcta antes de mirar casos realistas.
"""

import numpy as np
import pytest

from tools.analysis.monte_carlo import (
    simulate_equity_curves,
    compute_max_drawdown,
    compute_risk_of_ruin,
    summarize_outcomes,
)


# --- simulate_equity_curves -------------------------------------------------

def test_simulate_zero_pnl_keeps_capital_flat():
    """Si todos los trades son 0%, el equity nunca cambia."""
    pnl = np.zeros(50, dtype=np.float64)
    curves = simulate_equity_curves(pnl, initial_capital=1000.0, stake_pct=0.5,
                                     n_runs=10, n_trades_per_sim=20, seed=1)
    assert curves.shape == (10, 21)
    assert np.allclose(curves, 1000.0)


def test_simulate_constant_positive_pnl_grows_compound():
    """Con todos los trades a +10% y stake 50%, cada trade multiplica equity por 1.05."""
    pnl = np.full(100, 0.10, dtype=np.float64)
    curves = simulate_equity_curves(pnl, initial_capital=1000.0, stake_pct=0.5,
                                     n_runs=5, n_trades_per_sim=10, seed=1)
    # 10 trades de +10% al stake 50% -> 1000 * 1.05^10 = 1628.89
    expected = 1000.0 * (1.05 ** 10)
    assert np.allclose(curves[:, -1], expected)


def test_simulate_constant_negative_pnl_decays_compound():
    """Con todos los trades a -10% y stake 50%, cada trade multiplica equity por 0.95."""
    pnl = np.full(100, -0.10, dtype=np.float64)
    curves = simulate_equity_curves(pnl, initial_capital=1000.0, stake_pct=0.5,
                                     n_runs=5, n_trades_per_sim=10, seed=1)
    expected = 1000.0 * (0.95 ** 10)
    assert np.allclose(curves[:, -1], expected)


def test_simulate_first_column_is_initial_capital():
    """La primera columna de cada curva debe ser exactamente initial_capital."""
    pnl = np.array([0.05, -0.02, 0.08, -0.015], dtype=np.float64)
    curves = simulate_equity_curves(pnl, initial_capital=1000.0, stake_pct=0.5,
                                     n_runs=10, n_trades_per_sim=4, seed=1)
    assert np.all(curves[:, 0] == 1000.0)


def test_simulate_seed_is_deterministic():
    """Con la misma seed, dos llamadas deben dar el mismo resultado."""
    pnl = np.array([0.05, -0.02, 0.08, -0.015], dtype=np.float64)
    a = simulate_equity_curves(pnl, 1000.0, 0.5, n_runs=10, n_trades_per_sim=4, seed=42)
    b = simulate_equity_curves(pnl, 1000.0, 0.5, n_runs=10, n_trades_per_sim=4, seed=42)
    assert np.array_equal(a, b)


def test_simulate_different_seeds_differ():
    """Con seeds distintas, los resultados deben diferir (sanity check del bootstrap)."""
    pnl = np.array([0.05, -0.02, 0.08, -0.015], dtype=np.float64)
    a = simulate_equity_curves(pnl, 1000.0, 0.5, n_runs=10, n_trades_per_sim=4, seed=1)
    b = simulate_equity_curves(pnl, 1000.0, 0.5, n_runs=10, n_trades_per_sim=4, seed=2)
    assert not np.array_equal(a, b)


# --- compute_max_drawdown ---------------------------------------------------

def test_max_drawdown_flat_curve_is_zero():
    """Una curva siempre igual al capital inicial tiene DD = 0."""
    curves = np.full((5, 100), 1000.0)
    dd = compute_max_drawdown(curves)
    assert np.allclose(dd, 0.0)


def test_max_drawdown_monotonic_growth_is_zero():
    """Una curva que solo sube tampoco tiene drawdown."""
    curves = np.array([np.linspace(1000, 2000, 100)])
    dd = compute_max_drawdown(curves)
    assert np.allclose(dd, 0.0)


def test_max_drawdown_known_value():
    """Curva conocida: sube a 1500, baja a 750, sube a 1200. DD max = (1500-750)/1500 = 0.5."""
    curves = np.array([[1000, 1500, 750, 1200]], dtype=np.float64)
    dd = compute_max_drawdown(curves)
    assert dd[0] == pytest.approx(0.5)


# --- compute_risk_of_ruin ---------------------------------------------------

def test_risk_of_ruin_no_loss_gives_zero():
    """Si ninguna curva baja del capital inicial, ningun threshold se toca."""
    curves = np.array([[1000, 1100, 1200], [1000, 1050, 1150]], dtype=np.float64)
    ror = compute_risk_of_ruin(curves, initial_capital=1000.0,
                                ruin_thresholds=[0.10, 0.20, 0.50])
    assert ror[0.10] == 0.0
    assert ror[0.20] == 0.0
    assert ror[0.50] == 0.0


def test_risk_of_ruin_all_lose_gives_one():
    """Si todas las curvas bajan a 500 (50% drawdown), el RoR a -50% es 100%."""
    curves = np.array([[1000, 500, 600], [1000, 400, 700]], dtype=np.float64)
    ror = compute_risk_of_ruin(curves, initial_capital=1000.0,
                                ruin_thresholds=[0.30, 0.50])
    # min de cada run: 500 y 400. Ambos <= 1000 * 0.7 = 700 (toca -30%)
    # Ambos <= 1000 * 0.5 = 500 (toca -50%)
    assert ror[0.30] == 1.0
    assert ror[0.50] == 1.0


def test_risk_of_ruin_partial():
    """3 runs, 1 toca -50%, los otros 2 no. RoR a -50% = 1/3."""
    curves = np.array([
        [1000, 1100, 950],   # min 950, no toca -50%
        [1000, 800, 900],    # min 800, no toca -50%
        [1000, 400, 700],    # min 400, toca -50%
    ], dtype=np.float64)
    ror = compute_risk_of_ruin(curves, initial_capital=1000.0,
                                ruin_thresholds=[0.50])
    assert ror[0.50] == pytest.approx(1.0 / 3.0)


# --- summarize_outcomes -----------------------------------------------------

def test_summarize_flat_curves_gives_zero_returns():
    """Si todas las curvas terminan en initial_capital, todos los returns son 0."""
    curves = np.full((100, 50), 1000.0)
    s = summarize_outcomes(curves, initial_capital=1000.0)
    assert s["n_runs"] == 100
    assert s["n_trades"] == 49
    assert s["mean_final_equity"] == 1000.0
    assert s["pct_profitable_runs"] == 0.0  # 0 > 0 es False
    for p in [5, 25, 50, 75, 95]:
        assert s["final_return_pct"][p] == 0.0
        assert s["max_dd_pct"][p] == 0.0


def test_summarize_all_winning_curves():
    """Todas las curvas terminan arriba de initial_capital -> 100% rentables."""
    curves = np.array([[1000, 1100, 1200, 1300]] * 50, dtype=np.float64)
    s = summarize_outcomes(curves, initial_capital=1000.0)
    assert s["pct_profitable_runs"] == 100.0
    assert s["mean_final_equity"] == 1300.0
    assert s["median_final_equity"] == 1300.0


def test_summarize_returns_dict_structure():
    """El resumen debe tener todas las claves esperadas para que format_report no rompa."""
    curves = np.random.rand(10, 20) * 100 + 950
    s = summarize_outcomes(curves, initial_capital=1000.0)
    expected_keys = {"n_runs", "n_trades", "final_return_pct", "max_dd_pct",
                     "pct_profitable_runs", "mean_final_equity", "median_final_equity"}
    assert set(s.keys()) == expected_keys
    for p in [5, 25, 50, 75, 95]:
        assert p in s["final_return_pct"]
        assert p in s["max_dd_pct"]
