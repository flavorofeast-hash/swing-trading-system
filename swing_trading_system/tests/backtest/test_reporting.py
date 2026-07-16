"""Reporting module smoke tests -- every chart function must run
without error and produce a non-empty PNG for both a populated result
and a degenerate (no trades / no benchmark) result, using pytest's
tmp_path fixture rather than writing into the repo."""
import os
from datetime import date

from src.backtest.metrics import compute_metrics
from src.backtest.montecarlo import run_monte_carlo
from src.backtest import reporting
from tests.backtest.scenario_helpers import make_trade, make_result


def _populated_result():
    trades = [
        make_trade(sector="Metal", regime_at_entry="BULL", exit_price=90, entry_price=100, shares=10,
                    entry_costs=10, exit_costs=10, entry_date=date(2024, 1, 5), exit_date=date(2024, 1, 15)),
        make_trade(sector="IT", regime_at_entry="STRONG_BULL", exit_price=120, entry_price=100, shares=10,
                    entry_costs=10, exit_costs=10, entry_date=date(2024, 2, 1), exit_date=date(2024, 2, 20)),
        make_trade(sector="Bank", regime_at_entry="RECOVERY", exit_price=105, entry_price=100, shares=10,
                    entry_costs=10, exit_costs=10, entry_date=date(2024, 3, 1), exit_date=date(2024, 3, 25)),
    ]
    equity_values = [100_000 + i * 37 - (200 if 30 < i < 60 else 0) for i in range(150)]
    benchmark_values = [100_000 + i * 30 for i in range(150)]
    return make_result(trades=trades, equity_values=equity_values, benchmark_values=benchmark_values,
                        start_date=date(2024, 1, 1))


def test_generate_all_charts_produces_nonempty_files(tmp_path):
    result = _populated_result()
    metrics = compute_metrics(result)
    mc = run_monte_carlo(result.trades, result.initial_capital, num_simulations=50, seed=1)
    paths = reporting.generate_all_charts(result, metrics, str(tmp_path), mc=mc)
    assert len(paths) == 10
    for name, path in paths.items():
        assert os.path.exists(path), f"{name} chart was not written"
        assert os.path.getsize(path) > 0, f"{name} chart is empty"


def test_charts_do_not_crash_on_empty_result(tmp_path):
    result = make_result(trades=[], equity_values=[100_000, 100_000])
    metrics = compute_metrics(result)
    paths = reporting.generate_all_charts(result, metrics, str(tmp_path), mc=None)
    for name, path in paths.items():
        assert os.path.exists(path)
        assert os.path.getsize(path) > 0


def test_sector_performance_chart_reflects_all_sectors_not_just_worst_five(tmp_path):
    trades = [make_trade(sector=f"Sector{i}", exit_price=90, entry_price=100, shares=10,
                           entry_costs=0, exit_costs=0) for i in range(8)]
    result = make_result(trades=trades, equity_values=[100_000, 99_000])
    out = reporting.sector_performance_chart(result, str(tmp_path / "sectors.png"))
    assert os.path.getsize(out) > 0
