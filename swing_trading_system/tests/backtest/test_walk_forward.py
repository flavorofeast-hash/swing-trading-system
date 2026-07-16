"""Walk-forward / rolling / expanding window validation tests --
verifies fold boundaries, re-basing (a fold's own initial_capital is
the equity carried in from before it, not day-1 capital), and trade
attribution by exit_date, against a small hand-constructed equity
curve where the correct fold boundaries can be counted by hand."""
from datetime import date

import pytest

from src.backtest.walk_forward import (
    _slice_result, rolling_window_folds, expanding_window_folds, run_walk_forward_validation,
)
from tests.backtest.scenario_helpers import make_result, make_trade


def test_slice_result_rebases_initial_capital_to_window_start_equity():
    result = make_result(equity_values=[100_000, 101_000, 102_000, 103_000, 104_000])
    curve = result.equity_curve
    sub = _slice_result(result, curve[1].as_of, curve[3].as_of)
    assert sub.initial_capital == pytest.approx(101_000)
    assert sub.final_equity == pytest.approx(103_000)
    assert len(sub.equity_curve) == 3


def test_slice_result_attributes_trades_by_exit_date():
    t1 = make_trade(exit_date=date(2024, 1, 5))
    t2 = make_trade(exit_date=date(2024, 1, 20))
    result = make_result(trades=[t1, t2], equity_values=[100_000] * 10, start_date=date(2024, 1, 1))
    sub = _slice_result(result, date(2024, 1, 1), date(2024, 1, 8))
    assert sub.trades == [t1]


def test_slice_result_returns_none_when_window_has_no_data():
    result = make_result(equity_values=[100_000, 101_000], start_date=date(2024, 1, 1))
    sub = _slice_result(result, date(2025, 1, 1), date(2025, 2, 1))
    assert sub is None


def test_rolling_window_folds_produces_expected_number_and_boundaries():
    # 30 daily points, train_days=10, test_days=5, step_days=5 ->
    # folds start at index 10, 15, 20 (10+5+5+5=25 <= 30, next at 30 > 30-5).
    values = [100_000 + i * 100 for i in range(30)]
    result = make_result(equity_values=values, start_date=date(2024, 1, 1))
    folds = rolling_window_folds(result, train_days=10, test_days=5, step_days=5)
    assert len(folds) == 4   # start_idx 10, 15, 20, 25 (25+5=30<=30)
    assert folds[0].window_start == result.equity_curve[10].as_of
    assert folds[0].window_end == result.equity_curve[14].as_of
    assert folds[0].trading_days == 5


def test_expanding_window_folds_always_start_at_day_zero():
    values = [100_000 + i * 100 for i in range(30)]
    result = make_result(equity_values=values, start_date=date(2024, 1, 1))
    folds = expanding_window_folds(result, min_train_days=10, test_days=5, step_days=5)
    for f in folds:
        assert f.window_start == result.equity_curve[0].as_of
    # Endpoints should be strictly increasing across folds.
    ends = [f.window_end for f in folds]
    assert ends == sorted(ends)
    assert len(set(ends)) == len(ends)


def test_run_walk_forward_validation_reports_few_fold_warning_on_short_history():
    values = [100_000] * 60   # far shorter than default WF_MIN_TRAIN_DAYS=150
    result = make_result(equity_values=values, start_date=date(2024, 1, 1))
    report = run_walk_forward_validation(result)
    assert report.num_rolling_folds == 0
    assert any("too few" in w.lower() or "fold" in w.lower() for w in report.warnings)


def test_run_walk_forward_validation_no_parameters_refit_note_present():
    values = [100_000 + i * 50 for i in range(400)]
    result = make_result(equity_values=values, start_date=date(2024, 1, 1))
    report = run_walk_forward_validation(result)
    assert "no parameters were re-fit" in report.methodology_note.lower() or "re-fit" in report.methodology_note.lower()
    assert report.num_rolling_folds > 0
