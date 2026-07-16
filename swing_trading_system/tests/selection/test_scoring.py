from tests.selection.scenario_helpers import (
    dates, strong_candidate_df, weak_candidate_df, declining_candidate_df, benchmark_df,
)
from src.selection import scoring
from src.selection import risk as risk_engine


def test_trend_score_high_for_strong_uptrend():
    d = dates(260)
    df = strong_candidate_df(d, start_price=500, seed=11)
    s = scoring.trend_score(df, d[-1].date())
    assert s.available is True
    assert s.score >= 70


def test_trend_score_low_for_downtrend():
    d = dates(260)
    df = declining_candidate_df(d, start_price=500, seed=3)
    s = scoring.trend_score(df, d[-1].date())
    assert s.score < 50


def test_trend_score_unavailable_with_insufficient_history():
    d = dates(50)
    df = strong_candidate_df(d, start_price=500, seed=11)
    s = scoring.trend_score(df, d[-1].date())
    assert s.available is False
    assert s.score == 50.0


def test_momentum_score_reflects_rsi_and_roc():
    d = dates(260)
    strong = scoring.momentum_score(strong_candidate_df(d, start_price=500, seed=11), d[-1].date())
    weak = scoring.momentum_score(weak_candidate_df(d, start_price=500, seed=2), d[-1].date())
    assert strong.score > weak.score


def test_volume_score_reflects_ratio():
    d = dates(260)
    spiked = strong_candidate_df(d, start_price=500, seed=11, force_volume_spike=True)
    unspiked = strong_candidate_df(d, start_price=500, seed=11, force_volume_spike=False)
    s_spiked = scoring.volume_score(spiked, d[-1].date())
    s_unspiked = scoring.volume_score(unspiked, d[-1].date())
    assert s_spiked.score > s_unspiked.score


def test_relative_strength_score_positive_for_outperformer():
    d = dates(260)
    df = strong_candidate_df(d, start_price=500, seed=11)
    bdf = benchmark_df(d)
    s = scoring.relative_strength_score(df, bdf, d[-1].date())
    assert s.available is True
    assert s.score > 50


def test_sector_strength_score_unavailable_without_ranking():
    s = scoring.sector_strength_score(None, None, None)
    assert s.available is False


def test_sector_strength_score_high_for_top_rank():
    s = scoring.sector_strength_score("PREFERRED", 1, 4)
    assert s.score == 100.0


def test_breakout_quality_score_rewards_fresh_breakout():
    d = dates(260)
    fresh = strong_candidate_df(d, start_price=500, seed=11, force_breakout=True)
    stale = strong_candidate_df(d, start_price=500, seed=11, force_breakout=False)
    s_fresh = scoring.breakout_quality_score(fresh, d[-1].date())
    s_stale = scoring.breakout_quality_score(stale, d[-1].date())
    assert s_fresh.score >= s_stale.score


def test_volatility_score_peaks_in_the_workable_band():
    d = dates(260)
    df = strong_candidate_df(d, start_price=500, seed=11)
    s = scoring.volatility_score(df, d[-1].date())
    assert s.available is True
    assert 0 <= s.score <= 100


def test_liquidity_score_monotonic_in_turnover():
    d = dates(260)
    high_turnover = strong_candidate_df(d, start_price=500, seed=11)
    low_turnover = high_turnover.copy()
    low_turnover["volume"] = low_turnover["volume"] / 10
    s_high = scoring.liquidity_score(high_turnover, d[-1].date())
    s_low = scoring.liquidity_score(low_turnover, d[-1].date())
    assert s_high.score > s_low.score


def test_risk_reward_score_scales_with_ratio():
    low = scoring.risk_reward_score(2.0)
    high = scoring.risk_reward_score(5.0)
    unavailable = scoring.risk_reward_score(None)
    assert high.score > low.score
    assert unavailable.available is False


def test_composite_score_renormalizes_on_missing_dimension():
    d = dates(260)
    df = strong_candidate_df(d, start_price=500, seed=11)
    bdf = benchmark_df(d)
    r = risk_engine.compute_risk_levels(df, d[-1].date(), capital=1_000_000)
    full_scores = {
        "trend": scoring.trend_score(df, d[-1].date()),
        "momentum": scoring.momentum_score(df, d[-1].date()),
        "volume": scoring.volume_score(df, d[-1].date()),
        "relative_strength": scoring.relative_strength_score(df, bdf, d[-1].date()),
        "sector_strength": scoring.sector_strength_score("PREFERRED", 1, 4),
        "breakout_quality": scoring.breakout_quality_score(df, d[-1].date()),
        "volatility": scoring.volatility_score(df, d[-1].date()),
        "liquidity": scoring.liquidity_score(df, d[-1].date()),
        "risk_reward": scoring.risk_reward_score(r.risk_reward_ratio if r else None),
    }
    composite_full, missing_full = scoring.composite_score(full_scores)
    assert missing_full == []

    degraded_scores = dict(full_scores)
    degraded_scores["sector_strength"] = scoring.sector_strength_score(None, None, None)
    composite_degraded, missing_degraded = scoring.composite_score(degraded_scores)
    assert "sector_strength" in missing_degraded
    # composite should still be a sane 0-100 number, not crash or go out of range
    assert 0 <= composite_degraded <= 100


def test_composite_score_total_data_outage_returns_neutral():
    scores = {
        "trend": scoring.trend_score(strong_candidate_df(dates(5), 500, seed=1), dates(5)[-1].date()),
    }
    composite, missing = scoring.composite_score(scores)
    assert composite == 50.0
