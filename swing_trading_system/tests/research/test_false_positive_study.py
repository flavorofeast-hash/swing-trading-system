"""False-positive / filter trade-off tests -- verifies the threshold
sweep and net-effect arithmetic against hand-constructed trades where
which trades get "filtered" by a given threshold is known exactly."""
import pytest

from src.research.false_positive_study import evaluate_threshold, sweep_thresholds, best_tradeoff_per_dimension
from tests.backtest.scenario_helpers import make_trade


def _trades():
    return [
        # A losing trade with a weak volatility fit (30) -- a >=40 threshold would have filtered it.
        make_trade(exit_price=90, entry_price=100, shares=10, entry_costs=0, exit_costs=0,
                   dimension_scores_at_entry={"volatility": 30.0}),
        # A winning trade also with a weak volatility fit (35) -- collateral damage of the same threshold.
        make_trade(exit_price=110, entry_price=100, shares=10, entry_costs=0, exit_costs=0,
                   dimension_scores_at_entry={"volatility": 35.0}),
        # A winning trade with a strong volatility fit (80) -- never filtered.
        make_trade(exit_price=110, entry_price=100, shares=10, entry_costs=0, exit_costs=0,
                   dimension_scores_at_entry={"volatility": 80.0}),
    ]


def test_evaluate_threshold_counts_eliminated_trades_correctly():
    result = evaluate_threshold(_trades(), "volatility", threshold=40.0)
    assert result.losers_eliminated == 1
    assert result.winners_eliminated == 1
    assert result.losers_total_trades == 1
    assert result.winners_total_trades == 2


def test_evaluate_threshold_pnl_sums_correct():
    result = evaluate_threshold(_trades(), "volatility", threshold=40.0)
    assert result.net_pnl_of_eliminated_losers == pytest.approx(-100.0)
    assert result.net_pnl_of_eliminated_winners == pytest.approx(100.0)
    # Removing a -100 loser and a +100 winner nets to zero effect.
    assert result.net_effect_rs == pytest.approx(0.0)


def test_threshold_that_only_catches_losers_has_positive_net_effect():
    trades = [
        make_trade(exit_price=90, entry_price=100, shares=10, entry_costs=0, exit_costs=0,
                   dimension_scores_at_entry={"volatility": 10.0}),
        make_trade(exit_price=110, entry_price=100, shares=10, entry_costs=0, exit_costs=0,
                   dimension_scores_at_entry={"volatility": 80.0}),
    ]
    result = evaluate_threshold(trades, "volatility", threshold=20.0)
    assert result.losers_eliminated == 1
    assert result.winners_eliminated == 0
    assert result.net_effect_rs > 0


def test_threshold_below_all_scores_eliminates_nothing():
    result = evaluate_threshold(_trades(), "volatility", threshold=0.0)
    assert result.losers_eliminated == 0
    assert result.winners_eliminated == 0
    assert result.net_effect_rs == pytest.approx(0.0)


def test_sweep_thresholds_returns_one_result_per_threshold():
    results = sweep_thresholds(_trades(), "volatility", thresholds=(20.0, 40.0, 60.0, 90.0))
    assert len(results) == 4
    assert [r.threshold for r in results] == [20.0, 40.0, 60.0, 90.0]
    # Higher thresholds eliminate at least as many trades as lower ones.
    elim_counts = [r.losers_eliminated + r.winners_eliminated for r in results]
    assert elim_counts == sorted(elim_counts)


def test_best_tradeoff_per_dimension_picks_max_net_effect():
    trades = _trades()
    best = best_tradeoff_per_dimension(trades, ["volatility"], thresholds=(20.0, 40.0, 90.0))
    assert len(best) == 1
    # threshold=20 catches nothing (net 0); threshold=40 catches 1 loser + 1
    # winner (net 0); threshold=90 catches everything including the good
    # trade too -- the best (or tied-best) should be a non-negative outcome.
    assert best[0].net_effect_rs >= 0
