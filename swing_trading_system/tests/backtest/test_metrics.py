"""Performance metrics tests -- every formula checked against a
hand-computable synthetic BacktestResult, not the real 496-day run
(whose numbers can't be verified by inspection)."""
from datetime import date

import pytest

from src.backtest.metrics import (
    _cagr, _years_between, _max_consecutive, drawdown_series,
    monthly_returns_table, compute_metrics,
)
from tests.backtest.scenario_helpers import make_trade, make_result


def test_years_between_basic():
    years = _years_between(date(2024, 1, 1), date(2025, 1, 1))
    assert years == pytest.approx(366 / 365.25)


def test_cagr_simple_one_year_ten_percent():
    assert _cagr(100_000, 110_000, 1.0) == pytest.approx(10.0)


def test_cagr_two_years_doubling():
    # Doubling over 2 years -> (2**0.5 - 1) * 100 ~= 41.42%.
    assert _cagr(100_000, 200_000, 2.0) == pytest.approx(41.42, abs=0.01)


def test_cagr_final_zero_or_negative_is_minus_100():
    assert _cagr(100_000, 0, 1.0) == -100.0
    assert _cagr(100_000, -500, 1.0) == -100.0


def test_cagr_invalid_initial_or_years_is_zero():
    assert _cagr(0, 100_000, 1.0) == 0.0
    assert _cagr(100_000, 110_000, 0.0) == 0.0


def test_drawdown_series_tracks_peak_to_trough():
    curve_values = [100_000, 102_000, 101_000, 99_000, 103_000]
    result = make_result(equity_values=curve_values)
    dd = drawdown_series(result.equity_curve)
    assert dd[0] == pytest.approx(0.0)     # first point is its own peak
    assert dd[1] == pytest.approx(0.0)     # new peak, no drawdown
    assert dd[2] == pytest.approx((102_000 - 101_000) / 102_000 * 100)
    assert dd[3] == pytest.approx((102_000 - 99_000) / 102_000 * 100)
    assert dd[4] == pytest.approx(0.0)     # new peak again


def test_max_drawdown_via_compute_metrics():
    curve_values = [100_000, 102_000, 101_000, 99_000, 103_000]
    result = make_result(equity_values=curve_values)
    metrics = compute_metrics(result)
    assert metrics.max_drawdown_pct == pytest.approx((102_000 - 99_000) / 102_000 * 100)
    assert metrics.max_drawdown_rs == pytest.approx(3_000)


def test_monthly_returns_table_month_end_to_month_end():
    # Jan 1 -> Jan 31 -> Feb 28 (three points spanning two month
    # boundaries; make_equity_curve advances one calendar day per point,
    # so use explicit values sized to land on month-end days would be
    # brittle -- instead verify via the by-month-last-value rule directly.
    result = make_result(equity_values=[100_000] * 31 + [110_000] * 28, start_date=date(2024, 1, 1))
    table = monthly_returns_table(result.equity_curve)
    assert "2024-01" in table
    assert "2024-02" in table
    # January's last value in the 31-day run of 100_000 is still 100_000
    # (first equity_curve point is also 100_000) -> ~0% return for Jan.
    assert table["2024-01"] == pytest.approx(0.0)
    # February's last value is 110_000, prior (Jan) value was 100_000.
    assert table["2024-02"] == pytest.approx(10.0)


def test_no_trades_edge_case_does_not_crash():
    result = make_result(trades=[], equity_values=[100_000, 100_000])
    metrics = compute_metrics(result)
    assert metrics.total_trades == 0
    assert metrics.win_rate_pct == 0.0
    assert metrics.profit_factor == 0.0
    assert metrics.expectancy_rs == 0.0


def test_profit_factor_win_rate_expectancy_from_known_trades():
    trades = [
        make_trade(entry_price=100, exit_price=120, shares=10, entry_costs=10, exit_costs=10),   # gross=200, net=180
        make_trade(entry_price=100, exit_price=90, shares=10, entry_costs=10, exit_costs=10, exit_reason="STOP_LOSS"),  # gross=-100, net=-120
        make_trade(entry_price=100, exit_price=95, shares=10, entry_costs=10, exit_costs=10, exit_reason="STOP_LOSS"),  # gross=-50, net=-70
    ]
    result = make_result(trades=trades, equity_values=[100_000, 99_990])
    metrics = compute_metrics(result)
    gross_profit = 180.0
    gross_loss = 120.0 + 70.0
    assert metrics.total_trades == 3
    assert metrics.winning_trades == 1
    assert metrics.losing_trades == 2
    assert metrics.win_rate_pct == pytest.approx(1 / 3 * 100)
    assert metrics.profit_factor == pytest.approx(gross_profit / gross_loss)
    expected_expectancy = (180.0 - 120.0 - 70.0) / 3
    assert metrics.expectancy_rs == pytest.approx(expected_expectancy)
    assert metrics.largest_win_rs == pytest.approx(180.0)
    assert metrics.largest_loss_rs == pytest.approx(-120.0)
    assert metrics.avg_win_rs == pytest.approx(180.0)
    assert metrics.avg_loss_rs == pytest.approx((120.0 + 70.0) / 2)


def test_profit_factor_is_inf_when_no_losses_and_positive_profit():
    trades = [make_trade(entry_price=100, exit_price=110, shares=10, entry_costs=5, exit_costs=5)]
    result = make_result(trades=trades, equity_values=[100_000, 100_990])
    metrics = compute_metrics(result)
    assert metrics.profit_factor == float("inf")


def test_max_consecutive_wins_and_losses():
    trades = [
        make_trade(exit_price=110),   # win
        make_trade(exit_price=110),   # win
        make_trade(exit_price=90),    # loss
        make_trade(exit_price=90),    # loss
        make_trade(exit_price=90),    # loss
        make_trade(exit_price=110),   # win
    ]
    assert _max_consecutive(trades, win=True) == 2
    assert _max_consecutive(trades, win=False) == 3


def test_benchmark_alpha_is_strategy_cagr_minus_benchmark_cagr():
    result = make_result(
        equity_values=[100_000, 105_000, 110_000],
        benchmark_values=[100_000, 108_000, 115_000],
        start_date=date(2024, 1, 1),
    )
    metrics = compute_metrics(result)
    assert metrics.alpha_pct == pytest.approx(metrics.cagr_pct - metrics.benchmark_cagr_pct)
    # Benchmark outperformed the strategy here -> alpha should be negative.
    assert metrics.alpha_pct < 0


def test_total_return_pct_matches_final_vs_initial_capital():
    result = make_result(equity_values=[100_000, 95_000, 90_000], initial_capital=100_000)
    metrics = compute_metrics(result)
    assert metrics.total_return_pct == pytest.approx(-10.0)
