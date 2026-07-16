"""Monte Carlo engine tests -- determinism, edge cases (no trades,
all-winners, all-losers), and that "ruin" and "recovery" are detected
correctly against a hand-constructed trade sequence whose resampled
paths can be reasoned about directly."""
import pytest

from src.backtest.montecarlo import run_monte_carlo
from tests.backtest.scenario_helpers import make_trade


def test_no_trades_returns_warning_not_crash():
    result = run_monte_carlo([], initial_capital=100_000.0, num_simulations=100)
    assert result.num_trades_resampled == 0
    assert result.warnings


def test_deterministic_given_same_seed():
    trades = [make_trade(exit_price=p) for p in (110, 90, 105, 95, 120, 85)]
    r1 = run_monte_carlo(trades, initial_capital=100_000.0, num_simulations=200, seed=42)
    r2 = run_monte_carlo(trades, initial_capital=100_000.0, num_simulations=200, seed=42)
    assert r1.final_return_pct_percentiles == r2.final_return_pct_percentiles
    assert r1.max_drawdown_pct_percentiles == r2.max_drawdown_pct_percentiles
    assert r1.probability_of_ruin_pct == r2.probability_of_ruin_pct


def test_different_seed_can_produce_different_results():
    trades = [make_trade(exit_price=p) for p in (110, 90, 105, 95, 120, 85, 130, 80)]
    r1 = run_monte_carlo(trades, initial_capital=100_000.0, num_simulations=200, seed=1)
    r2 = run_monte_carlo(trades, initial_capital=100_000.0, num_simulations=200, seed=2)
    # Not a strict requirement that they must differ, but with 8 trades
    # and 200 sims two different seeds should not coincidentally match
    # on every single percentile.
    assert (r1.final_return_pct_percentiles != r2.final_return_pct_percentiles or
            r1.max_drawdown_pct_percentiles != r2.max_drawdown_pct_percentiles)


def test_all_winning_trades_never_ruins():
    trades = [make_trade(entry_price=100, exit_price=110, shares=10, entry_costs=1, exit_costs=1) for _ in range(10)]
    result = run_monte_carlo(trades, initial_capital=100_000.0, num_simulations=100, seed=1)
    assert result.probability_of_ruin_pct == 0.0
    assert result.final_return_pct_percentiles["p50"] > 0


def test_catastrophic_losses_trigger_ruin_detection():
    # Every resample is a near-total loss -- probability of ruin must be 100%.
    trades = [make_trade(entry_price=100, exit_price=100, shares=1,
                          entry_costs=0, exit_costs=0)
              for _ in range(5)]
    # Force massive losses directly via net_pnl by using a huge share count and price drop.
    trades = [make_trade(entry_price=1000, exit_price=10, shares=90, entry_costs=0, exit_costs=0)
              for _ in range(5)]
    result = run_monte_carlo(trades, initial_capital=100_000.0, num_simulations=50, seed=1)
    assert result.probability_of_ruin_pct == 100.0


def test_num_simulations_and_trades_resampled_recorded_correctly():
    trades = [make_trade(exit_price=p) for p in (110, 90, 105)]
    result = run_monte_carlo(trades, initial_capital=50_000.0, num_simulations=37, seed=7)
    assert result.num_simulations == 37
    assert result.num_trades_resampled == 3
    assert result.initial_capital == 50_000.0


def test_percentiles_are_monotonic_nondecreasing():
    trades = [make_trade(exit_price=p) for p in (110, 90, 105, 95, 120, 85, 130, 80, 140, 70)]
    result = run_monte_carlo(trades, initial_capital=100_000.0, num_simulations=500, seed=3)
    levels = ["p5", "p25", "p50", "p75", "p95"]
    values = [result.final_return_pct_percentiles[l] for l in levels]
    assert values == sorted(values)
