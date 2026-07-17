"""Compression Score tests -- design blueprint Section 4. Verifies the
positive case (a genuinely tightened trailing-window range gets
flagged as compressed), the negative control (a deliberately widened
tail is NOT flagged), insufficient-history handling, and the
exclude_last=True behavior engine.py depends on to avoid the trigger
session un-classifying itself."""
from src.entry_v2.compression import compute_compression
from tests.entry_v2.scenario_helpers import dates, compressed_then_breakout_df, flat_no_compression_df


def test_compressed_series_is_flagged_compressed():
    d = dates(260)
    df = compressed_then_breakout_df(d, compressed_days=45, breakout_on_last=False)
    as_of = d[-1].date()
    res = compute_compression(df, as_of)
    assert res.available
    assert res.is_compressed is True
    assert res.sessions_compressed >= 3
    assert res.score > 60   # more compressed than the 50-neutral midpoint


def test_widened_tail_is_not_flagged_compressed():
    d = dates(260)
    df = flat_no_compression_df(d)
    as_of = d[-1].date()
    res = compute_compression(df, as_of)
    assert res.available
    assert res.is_compressed is False
    assert res.sessions_compressed == 0


def test_insufficient_history_is_unavailable_not_fabricated():
    d = dates(60)   # well short of COMPRESSION_LOOKBACK_DAYS + warmup
    df = compressed_then_breakout_df(dates(260), compressed_days=45, breakout_on_last=False).iloc[:60].reset_index(drop=True)
    as_of = d[-1].date()
    res = compute_compression(df, as_of)
    assert res.available is False
    assert res.score == 50.0   # neutral, never a fabricated compressed/uncompressed verdict
    assert res.is_compressed is False


def test_exclude_last_ignores_the_trigger_sessions_own_wide_candle():
    d = dates(260)
    df = compressed_then_breakout_df(d, compressed_days=45, breakout_on_last=True)
    as_of = d[-1].date()   # the breakout/trigger day itself

    without_exclude = compute_compression(df, as_of, exclude_last=False)
    with_exclude = compute_compression(df, as_of, exclude_last=True)

    # The breakout candle itself is wide -- without exclude_last, the
    # trigger day un-classifies itself as compressed.
    assert without_exclude.is_compressed is False
    # With exclude_last=True (what engine.py actually uses for pathway
    # selection/scoring), the state HEADING INTO today's trigger is
    # correctly still read as compressed.
    assert with_exclude.is_compressed is True
    assert with_exclude.sessions_compressed >= 3


def test_score_is_higher_for_a_genuinely_compressed_series_than_a_widened_one():
    d = dates(260)
    compressed_score = compute_compression(compressed_then_breakout_df(d, compressed_days=45, breakout_on_last=False),
                                            d[-1].date()).score
    widened_score = compute_compression(flat_no_compression_df(d), d[-1].date()).score
    assert compressed_score > widened_score
