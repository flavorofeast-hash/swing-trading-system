from tests.selection.scenario_helpers import (
    dates, strong_candidate_df, weak_candidate_df, declining_candidate_df,
    illiquid_candidate_df, high_volatility_candidate_df, benchmark_df,
)
from src.selection import filters


def test_regime_approval_blocks_on_capital_preservation():
    ok, reason, detail = filters.regime_approval(True, True, "STRONG_BEAR")
    assert ok is False
    assert reason == "Market Regime Restriction"


def test_regime_approval_blocks_when_new_buys_not_allowed():
    ok, reason, detail = filters.regime_approval(False, False, "DISTRIBUTION")
    assert ok is False
    assert reason == "Market Regime Restriction"


def test_regime_approval_passes_when_allowed():
    ok, reason, detail = filters.regime_approval(True, False, "BULL")
    assert ok is True


def test_sector_approval_skips_when_ranking_unavailable():
    ok, reason, detail = filters.sector_approval(None, sector_ranking_available=False)
    assert ok is True


def test_sector_approval_fails_unknown_sector_when_ranking_available():
    ok, reason, detail = filters.sector_approval(None, sector_ranking_available=True)
    assert ok is False
    assert reason == "Sector Weakness"


def test_sector_approval_fails_non_preferred_status():
    ok, reason, detail = filters.sector_approval("NEUTRAL", sector_ranking_available=True)
    assert ok is False


def test_sector_approval_passes_preferred():
    ok, reason, detail = filters.sector_approval("PREFERRED", sector_ranking_available=True)
    assert ok is True


def test_liquidity_filter_passes_strong_candidate():
    d = dates(260)
    df = strong_candidate_df(d, start_price=500, seed=11)
    ok, reason, detail = filters.liquidity_filter(df, d[-1].date())
    assert ok is True


def test_liquidity_filter_rejects_illiquid_stock():
    d = dates(260)
    df = illiquid_candidate_df(d, start_price=500)
    ok, reason, detail = filters.liquidity_filter(df, d[-1].date())
    assert ok is False
    assert reason == "Low Volume"


def test_trend_filter_passes_strong_uptrend():
    d = dates(260)
    df = strong_candidate_df(d, start_price=500, seed=11)
    ok, reason, detail = filters.trend_filter(df, d[-1].date())
    assert ok is True


def test_trend_filter_rejects_declining_stock():
    d = dates(260)
    df = declining_candidate_df(d, start_price=500, seed=3)
    ok, reason, detail = filters.trend_filter(df, d[-1].date())
    assert ok is False
    assert reason == "Weak Trend"


def test_trend_filter_rejects_directionless_stock():
    d = dates(260)
    df = weak_candidate_df(d, start_price=500, seed=2)
    ok, reason, detail = filters.trend_filter(df, d[-1].date())
    assert ok is False


def test_momentum_filter_passes_strong_candidate():
    d = dates(260)
    df = strong_candidate_df(d, start_price=500, seed=11)
    ok, reason, detail = filters.momentum_filter(df, d[-1].date())
    assert ok is True


def test_volume_confirmation_rejects_without_spike():
    d = dates(260)
    df = strong_candidate_df(d, start_price=500, seed=11, force_volume_spike=False)
    ok, reason, detail = filters.volume_confirmation_filter(df, d[-1].date())
    assert ok is False
    assert reason == "Low Volume"


def test_relative_strength_filter_passes_outperformer():
    d = dates(260)
    df = strong_candidate_df(d, start_price=500, seed=11)
    bdf = benchmark_df(d)
    ok, reason, detail = filters.relative_strength_filter(df, bdf, d[-1].date())
    assert ok is True


def test_relative_strength_filter_rejects_underperformer():
    d = dates(260)
    df = declining_candidate_df(d, start_price=500, seed=3)
    bdf = benchmark_df(d)
    ok, reason, detail = filters.relative_strength_filter(df, bdf, d[-1].date())
    assert ok is False
    assert reason == "Weak Relative Strength"


def test_volatility_filter_rejects_extreme_volatility():
    d = dates(260)
    df = high_volatility_candidate_df(d, start_price=500)
    ok, reason, detail = filters.volatility_filter(df, d[-1].date())
    assert ok is False
    assert reason == "High Volatility"


def test_volatility_filter_passes_workable_volatility():
    d = dates(260)
    df = strong_candidate_df(d, start_price=500, seed=11)
    ok, reason, detail = filters.volatility_filter(df, d[-1].date())
    assert ok is True


def test_risk_assessment_filter_rejects_poor_rr():
    ok, reason, detail = filters.risk_assessment_filter(risk_reward_ratio=1.2, risk_pct=2.0)
    assert ok is False
    assert reason == "Poor Risk Reward"


def test_risk_assessment_filter_rejects_excessive_risk_pct():
    ok, reason, detail = filters.risk_assessment_filter(risk_reward_ratio=3.0, risk_pct=12.0)
    assert ok is False


def test_risk_assessment_filter_passes_good_setup():
    ok, reason, detail = filters.risk_assessment_filter(risk_reward_ratio=2.5, risk_pct=3.0)
    assert ok is True


def test_missing_data_does_not_crash_any_filter():
    d = dates(5)
    df = strong_candidate_df(d, start_price=500, seed=11)
    as_of = d[-1].date()
    # Every filter should degrade to a clean rejection, never an exception,
    # when there isn't enough history.
    assert filters.trend_filter(df, as_of)[0] is False
    assert filters.momentum_filter(df, as_of)[0] is False
    assert filters.volume_confirmation_filter(df, as_of)[0] is False
    assert filters.volatility_filter(df, as_of)[0] is False
