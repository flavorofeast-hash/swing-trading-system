from tests.regime.scenario_helpers import price_series
from tests.selection.scenario_helpers import dates, strong_candidate_df
from src.selection import risk as risk_engine
from src.selection import config


def test_risk_reward_ratio_is_not_a_constant_across_different_setups():
    """The single most important regression test in this module: the
    legacy MasterScreener bug forced R:R to always be exactly 2.0.
    These three synthetic stocks have deliberately different price
    structure/volatility, so their R:R must differ."""
    d = dates(260)
    stock_a = price_series(d, 500, daily_drift_pct=0.15, daily_vol_pct=1.0, seed=5)
    stock_b = price_series(d, 1200, daily_drift_pct=0.08, daily_vol_pct=2.0, seed=7)
    stock_c = price_series(d, 300, daily_drift_pct=0.25, daily_vol_pct=0.5, seed=9)

    as_of = d[-1].date()
    ratios = []
    for df in (stock_a, stock_b, stock_c):
        r = risk_engine.compute_risk_levels(df, as_of, capital=1_000_000)
        assert r is not None
        ratios.append(round(r.risk_reward_ratio, 4))

    assert len(set(ratios)) == len(ratios), f"R:R ratios must differ across setups, got {ratios}"
    assert not all(r == 2.0 for r in ratios), "R:R must never be a hardcoded 2.0"


def test_targets_are_strictly_increasing():
    d = dates(260)
    df = strong_candidate_df(d, start_price=500, seed=11)
    r = risk_engine.compute_risk_levels(df, d[-1].date(), capital=1_000_000)
    assert r.target_1 < r.target_2 < r.target_3


def test_stop_is_below_entry():
    d = dates(260)
    df = strong_candidate_df(d, start_price=500, seed=11)
    r = risk_engine.compute_risk_levels(df, d[-1].date(), capital=1_000_000)
    assert r.initial_stop < r.entry
    assert r.risk_pct > 0


def test_blue_sky_breakout_uses_atr_fallback_and_still_clears_min_rr():
    """A stock making a fresh all-time high (no structural resistance in
    any window) should fall back to the ATR-based target projection and
    still clear the minimum R:R bar -- not be penalized for having
    "too clean" a chart."""
    d = dates(260)
    df = strong_candidate_df(d, start_price=500, seed=11)
    r = risk_engine.compute_risk_levels(df, d[-1].date(), capital=1_000_000)
    assert r.risk_reward_ratio >= config.RISK_MIN_REWARD_RATIO


def test_position_size_respects_capital_at_risk():
    d = dates(260)
    df = strong_candidate_df(d, start_price=500, seed=11)
    capital = 1_000_000
    r = risk_engine.compute_risk_levels(df, d[-1].date(), capital=capital)
    expected_budget = capital * (config.RISK_PER_TRADE_PCT_OF_CAPITAL / 100)
    assert r.capital_at_risk <= expected_budget * 1.01  # small rounding tolerance


def test_position_size_multiplier_scales_shares():
    d = dates(260)
    df = strong_candidate_df(d, start_price=500, seed=11)
    as_of = d[-1].date()
    full = risk_engine.compute_risk_levels(df, as_of, capital=1_000_000, position_size_multiplier=1.0)
    half = risk_engine.compute_risk_levels(df, as_of, capital=1_000_000, position_size_multiplier=0.5)
    assert half.position_size_shares <= full.position_size_shares


def test_max_position_value_caps_shares():
    d = dates(260)
    df = strong_candidate_df(d, start_price=500, seed=11)
    as_of = d[-1].date()
    uncapped = risk_engine.compute_risk_levels(df, as_of, capital=10_000_000)
    capped = risk_engine.compute_risk_levels(df, as_of, capital=10_000_000, max_position_value=10_000)
    assert capped.position_size_value <= 10_000 + capped.entry  # within one share's worth
    assert capped.position_size_shares <= uncapped.position_size_shares


def test_insufficient_history_returns_none_not_a_crash():
    d = dates(5)
    df = strong_candidate_df(d, start_price=500, seed=11)
    r = risk_engine.compute_risk_levels(df, d[-1].date(), capital=1_000_000)
    assert r is None
