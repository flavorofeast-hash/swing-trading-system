"""Confirmation Engine tests -- design blueprint Section 5: Support
Retest, Base Formation, Higher Low/High structure, Pullback
eligibility, and the two pathway-evaluation functions (including their
mandatory-trigger requirements: volume_expansion for the Compression
pathway, higher_low for the Pullback pathway)."""
from src.entry_v2 import config as v2_config
from src.entry_v2.compression import compute_compression
from src.entry_v2.confirmation import (
    support_retest, higher_low, higher_high, base_formation, pullback_eligible,
    evaluate_compression_pathway, evaluate_pullback_pathway,
)
from src.entry_v2.volume_signals import compute_volume_signals
from src.selection import scoring as sel_scoring
from tests.entry_v2.scenario_helpers import (
    dates, breakout_then_retest_df, higher_low_df, flat_no_compression_df,
    compressed_then_breakout_df, shallow_pullback_df,
)


def test_support_retest_detected_after_breakout_and_pullback():
    d = dates(260)
    df = breakout_then_retest_df(d)
    assert support_retest(df, d[-1].date()) is True


def test_support_retest_false_without_any_breakout():
    d = dates(260)
    df = flat_no_compression_df(d)
    assert support_retest(df, d[-1].date()) is False


def test_higher_low_true_for_uptrend_with_rising_lows():
    d = dates(260)
    df = higher_low_df(d)
    assert higher_low(df, d[-1].date()) is True


def test_higher_low_false_when_recent_low_undercuts_prior_low():
    d = dates(260)
    df = higher_low_df(d, seed=6)
    n = len(df)
    df.loc[n - 5, "low"] = df["close"].iloc[n - 25] * 0.5   # force an unambiguous fresh lower low
    assert higher_low(df, d[-1].date()) is False


def test_base_formation_requires_a_sustained_compression_not_a_brief_pause():
    d = dates(260)
    long_compression = compressed_then_breakout_df(d, compressed_days=45, breakout_on_last=False)
    short_compression = compressed_then_breakout_df(d, compressed_days=5, breakout_on_last=False)
    as_of = d[-1].date()
    assert base_formation(long_compression, as_of) is True
    assert base_formation(short_compression, as_of) is False


def test_pullback_eligible_true_for_a_genuine_shallow_retracement():
    d = dates(260)
    df = shallow_pullback_df(d, pullback_pct=3.5)
    eligible, retracement_pct, detail = pullback_eligible(df, d[-1].date())
    assert eligible is True
    assert v2_config.PULLBACK_MIN_RETRACEMENT_PCT <= retracement_pct <= v2_config.PULLBACK_MAX_RETRACEMENT_PCT


def test_pullback_not_eligible_when_retracement_too_shallow():
    d = dates(260)
    df = higher_low_df(d)   # sits right at/near its own high, essentially no retracement
    eligible, retracement_pct, detail = pullback_eligible(df, d[-1].date())
    assert eligible is False


def test_pullback_not_eligible_when_retracement_too_deep():
    d = dates(260)
    df = shallow_pullback_df(d, pullback_pct=25.0)   # a 25% retracement is not "shallow"
    eligible, retracement_pct, detail = pullback_eligible(df, d[-1].date())
    assert eligible is False
    assert retracement_pct > v2_config.PULLBACK_MAX_RETRACEMENT_PCT


def test_compression_pathway_requires_volume_expansion_as_mandatory_trigger():
    d = dates(260)
    df = compressed_then_breakout_df(d, compressed_days=45, breakout_on_last=False)   # never resolves -- no expansion
    as_of = d[-1].date()
    comp = compute_compression(df, as_of, exclude_last=True)
    vol = compute_volume_signals(df, as_of)
    bq = sel_scoring.breakout_quality_score(df, as_of)
    mo = sel_scoring.momentum_score(df, as_of)
    result = evaluate_compression_pathway(df, as_of, vol, comp, {"breakout_quality": bq, "momentum": mo})
    assert vol.expansion_detected is False
    assert result.passed is False
    assert "volume_expansion" in result.reason


def test_compression_pathway_passes_when_volume_expansion_and_enough_support():
    d = dates(260)
    df = compressed_then_breakout_df(d, compressed_days=45, breakout_on_last=True)
    as_of = d[-1].date()
    comp = compute_compression(df, as_of, exclude_last=True)
    vol = compute_volume_signals(df, as_of)
    bq = sel_scoring.breakout_quality_score(df, as_of)
    mo = sel_scoring.momentum_score(df, as_of)
    result = evaluate_compression_pathway(df, as_of, vol, comp, {"breakout_quality": bq, "momentum": mo})
    assert vol.expansion_detected is True
    assert result.passed is True
    assert result.confirmation_quality_score > 0


def test_pullback_pathway_requires_higher_low_as_mandatory_structural_check():
    d = dates(260)
    df = higher_low_df(d, seed=6)
    n = len(df)
    df.loc[n - 5, "low"] = df["close"].iloc[n - 25] * 0.5   # destroy the higher-low structure
    as_of = d[-1].date()
    bq = sel_scoring.breakout_quality_score(df, as_of)
    mo = sel_scoring.momentum_score(df, as_of)
    result = evaluate_pullback_pathway(df, as_of, {"breakout_quality": bq, "momentum": mo})
    assert higher_low(df, as_of) is False
    assert result.passed is False
    assert "higher_low" in result.reason


def test_pullback_pathway_passes_with_higher_low_and_enough_support():
    d = dates(260)
    df = higher_low_df(d)
    as_of = d[-1].date()
    bq = sel_scoring.breakout_quality_score(df, as_of)
    mo = sel_scoring.momentum_score(df, as_of)
    result = evaluate_pullback_pathway(df, as_of, {"breakout_quality": bq, "momentum": mo})
    assert higher_low(df, as_of) is True
    assert result.passed is True
