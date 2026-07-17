"""Volume Dry-Up / Volume Expansion tests -- design blueprint Section
5, Model 3.7."""
from src.entry_v2.volume_signals import compute_volume_signals
from tests.entry_v2.scenario_helpers import dates, declining_volume_df, stable_volume_df


def test_declining_volume_is_flagged_as_dryup():
    d = dates(160)
    df = declining_volume_df(d, decline_days=15, expansion_on_last=False)
    as_of = d[-1].date()
    res = compute_volume_signals(df, as_of)
    assert res.available
    assert res.dryup_detected is True
    assert res.dryup_declining_sessions >= 10


def test_rising_volume_is_not_flagged_as_dryup_or_expansion():
    d = dates(160)
    df = stable_volume_df(d)
    as_of = d[-1].date()
    res = compute_volume_signals(df, as_of)
    assert res.available
    assert res.dryup_detected is False
    assert res.expansion_detected is False


def test_volume_spike_on_top_of_dryup_is_flagged_as_expansion():
    d = dates(160)
    df = declining_volume_df(d, decline_days=15, expansion_on_last=True)
    as_of = d[-1].date()
    res = compute_volume_signals(df, as_of)
    assert res.dryup_detected is True
    assert res.expansion_detected is True
    assert res.expansion_ratio >= 1.5


def test_no_spike_means_no_expansion():
    d = dates(160)
    df = declining_volume_df(d, decline_days=15, expansion_on_last=False)
    as_of = d[-1].date()
    res = compute_volume_signals(df, as_of)
    assert res.expansion_detected is False
    assert res.expansion_ratio < 1.5


def test_insufficient_history_is_unavailable():
    d = dates(10)
    df = declining_volume_df(dates(160), decline_days=15).iloc[:10].reset_index(drop=True)
    res = compute_volume_signals(df, d[-1].date())
    assert res.available is False
    assert res.dryup_detected is False
    assert res.expansion_detected is False
