"""Pattern discovery tests -- bucket assignment boundaries and
aggregation correctness against small hand-checkable trade sets."""
import pytest
from datetime import date

from src.research.pattern_discovery import (
    holding_period_bucket, volatility_fit_bucket, confidence_bucket,
    by_regime, by_sector, by_holding_period, by_volatility_fit, by_confidence, by_entry_month,
    common_winner_loser_characteristics,
)
from tests.backtest.scenario_helpers import make_trade


def test_holding_period_bucket_boundaries():
    assert holding_period_bucket(0) == "0-10 sessions"
    assert holding_period_bucket(10) == "0-10 sessions"
    assert holding_period_bucket(11) == "11-20 sessions"
    assert holding_period_bucket(20) == "11-20 sessions"
    assert holding_period_bucket(21) == "21-30 sessions"
    assert holding_period_bucket(31) == "31+ sessions"


def test_volatility_fit_bucket_boundaries():
    assert volatility_fit_bucket(39.9) == "Poor fit (<40)"
    assert volatility_fit_bucket(40.0) == "Medium fit (40-70)"
    assert volatility_fit_bucket(69.9) == "Medium fit (40-70)"
    assert volatility_fit_bucket(70.0) == "Good fit (70-100)"


def test_confidence_bucket_boundaries():
    assert confidence_bucket(49) == "<50"
    assert confidence_bucket(50) == "50-69"
    assert confidence_bucket(69) == "50-69"
    assert confidence_bucket(70) == "70+"


def test_by_regime_aggregates_correctly():
    trades = [
        make_trade(regime_at_entry="BULL", exit_price=110, entry_price=100, shares=10, entry_costs=0, exit_costs=0),
        make_trade(regime_at_entry="BULL", exit_price=90, entry_price=100, shares=10, entry_costs=0, exit_costs=0),
        make_trade(regime_at_entry="PANIC", exit_price=80, entry_price=100, shares=10, entry_costs=0, exit_costs=0),
    ]
    stats = by_regime(trades)
    by_key = {s.bucket: s for s in stats}
    assert by_key["BULL"].trade_count == 2
    assert by_key["BULL"].win_rate_pct == pytest.approx(50.0)
    assert by_key["BULL"].total_net_pnl == pytest.approx(100 - 100)  # +100 and -100 net to 0
    assert by_key["PANIC"].total_net_pnl == pytest.approx(-200)
    # Sorted best (highest avg_net_pnl) first.
    assert stats[0].bucket == "BULL"


def test_by_sector_by_holding_period_by_volatility_by_confidence_run_without_error():
    trades = [
        make_trade(sector="Metal", entry_date=date(2024, 1, 1), exit_date=date(2024, 1, 6),
                   dimension_scores_at_entry={"volatility": 30.0}, confidence_at_entry=40),
        make_trade(sector="IT", entry_date=date(2024, 1, 1), exit_date=date(2024, 1, 26),
                   dimension_scores_at_entry={"volatility": 80.0}, confidence_at_entry=85),
    ]
    assert len(by_sector(trades)) == 2
    assert len(by_holding_period(trades)) == 2
    assert len(by_volatility_fit(trades)) == 2
    assert len(by_confidence(trades)) == 2


def test_by_entry_month_groups_by_year_month():
    trades = [
        make_trade(entry_date=date(2024, 3, 5), exit_date=date(2024, 3, 15)),
        make_trade(entry_date=date(2024, 3, 20), exit_date=date(2024, 3, 25)),
        make_trade(entry_date=date(2024, 4, 1), exit_date=date(2024, 4, 10)),
    ]
    stats = by_entry_month(trades)
    buckets = {s.bucket: s.trade_count for s in stats}
    assert buckets["2024-03"] == 2
    assert buckets["2024-04"] == 1


def test_common_characteristics_splits_winners_and_losers():
    trades = [
        make_trade(exit_price=110, entry_price=100, shares=10, entry_costs=0, exit_costs=0,
                   composite_score_at_entry=80.0, confidence_at_entry=90,
                   entry_date=date(2024, 1, 1), exit_date=date(2024, 1, 11)),
        make_trade(exit_price=90, entry_price=100, shares=10, entry_costs=0, exit_costs=0,
                   composite_score_at_entry=72.0, confidence_at_entry=55,
                   entry_date=date(2024, 1, 1), exit_date=date(2024, 1, 21)),
    ]
    summary = common_winner_loser_characteristics(trades)
    assert summary["winners_count"] == 1
    assert summary["losers_count"] == 1
    assert summary["avg_composite_score"]["winners"] == pytest.approx(80.0)
    assert summary["avg_composite_score"]["losers"] == pytest.approx(72.0)
    assert summary["avg_confidence"]["winners"] == pytest.approx(90)
    assert summary["avg_confidence"]["losers"] == pytest.approx(55)


def test_empty_trades_do_not_crash_bucketing():
    assert by_regime([]) == []
    assert by_sector([]) == []
    summary = common_winner_loser_characteristics([])
    assert summary["winners_count"] == 0
    assert summary["losers_count"] == 0
