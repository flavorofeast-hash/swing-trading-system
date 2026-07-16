"""Feature importance tests -- verifies the correlation/ranking
mechanics against hand-constructed trades where the correct answer is
known by design (a dimension perfectly separating winners from losers
should rank highest; a dimension identical across all trades should
show zero correlation)."""
import pytest

from src.research.feature_importance import compute_feature_importance, DIMENSIONS
from tests.backtest.scenario_helpers import make_trade


def test_perfectly_separating_dimension_ranks_highest():
    trades = []
    for i in range(5):
        trades.append(make_trade(exit_price=110, dimension_scores_at_entry={"trend": 90.0, "momentum": 50.0}))
    for i in range(5):
        trades.append(make_trade(exit_price=90, dimension_scores_at_entry={"trend": 10.0, "momentum": 50.0}))
    results = compute_feature_importance(trades)
    by_name = {r.dimension: r for r in results}
    assert by_name["trend"].mean_score_diff > 0
    assert abs(by_name["trend"].corr_with_win) > abs(by_name["momentum"].corr_with_win)
    assert results[0].dimension == "trend"   # sorted best-first


def test_constant_dimension_has_zero_correlation():
    trades = [make_trade(exit_price=p, dimension_scores_at_entry={"volume": 70.0}) for p in (110, 90, 110, 90)]
    results = compute_feature_importance(trades)
    volume_result = next(r for r in results if r.dimension == "volume")
    assert volume_result.corr_with_win == pytest.approx(0.0)
    assert volume_result.corr_with_net_pnl == pytest.approx(0.0)
    assert "LOW/NO" in volume_result.verdict


def test_missing_dimension_excluded_not_defaulted():
    trades = [make_trade(dimension_scores_at_entry={"trend": 80.0})]  # no "momentum" key at all
    results = compute_feature_importance(trades)
    names = {r.dimension for r in results}
    assert "momentum" not in names
    assert "trend" in names


def test_empty_trades_returns_empty_list():
    assert compute_feature_importance([]) == []


def test_mean_scores_computed_correctly():
    trades = [
        make_trade(exit_price=110, dimension_scores_at_entry={"liquidity": 80.0}),
        make_trade(exit_price=110, dimension_scores_at_entry={"liquidity": 60.0}),
        make_trade(exit_price=90, dimension_scores_at_entry={"liquidity": 20.0}),
    ]
    results = compute_feature_importance(trades)
    liq = next(r for r in results if r.dimension == "liquidity")
    assert liq.mean_score_winners == pytest.approx(70.0)
    assert liq.mean_score_losers == pytest.approx(20.0)
    assert liq.mean_score_diff == pytest.approx(50.0)


def test_all_nine_dimensions_recognized():
    trades = [make_trade(dimension_scores_at_entry={d: 55.0 for d in DIMENSIONS})]
    results = compute_feature_importance(trades)
    assert {r.dimension for r in results} == set(DIMENSIONS)
