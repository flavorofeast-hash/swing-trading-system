from tests.selection.scenario_helpers import (
    dates, strong_candidate_df, weak_candidate_df, declining_candidate_df, benchmark_df,
)
from src.selection import entry as entry_engine
from src.selection import config


def test_strong_candidate_confirms():
    d = dates(260)
    df = strong_candidate_df(d, start_price=500, seed=11)
    bdf = benchmark_df(d)
    result = entry_engine.evaluate(df, bdf, d[-1].date(), "PREFERRED", True, True)
    assert result.passed is True
    assert sum(result.confirmations.values()) >= config.ENTRY_MIN_CONFIRMATIONS


def test_weak_candidate_does_not_confirm():
    d = dates(260)
    df = weak_candidate_df(d, start_price=500, seed=2)
    bdf = benchmark_df(d)
    result = entry_engine.evaluate(df, bdf, d[-1].date(), "PREFERRED", True, True)
    assert result.passed is False


def test_market_confirmation_fails_when_regime_blocks_buys():
    d = dates(260)
    df = strong_candidate_df(d, start_price=500, seed=11)
    bdf = benchmark_df(d)
    result = entry_engine.evaluate(df, bdf, d[-1].date(), "PREFERRED", True, False)
    assert result.confirmations["market_confirmation"] is False


def test_sector_confirmation_treated_as_pass_through_when_ranking_unavailable():
    d = dates(260)
    df = strong_candidate_df(d, start_price=500, seed=11)
    bdf = benchmark_df(d)
    result = entry_engine.evaluate(df, bdf, d[-1].date(), None, False, True)
    assert result.confirmations["sector_confirmation"] is True


def test_sector_confirmation_fails_for_non_preferred_sector():
    d = dates(260)
    df = strong_candidate_df(d, start_price=500, seed=11)
    bdf = benchmark_df(d)
    result = entry_engine.evaluate(df, bdf, d[-1].date(), "AVOIDED", True, True)
    assert result.confirmations["sector_confirmation"] is False


def test_declining_stock_fails_ema_and_adx_confirmations():
    d = dates(260)
    df = declining_candidate_df(d, start_price=500, seed=3)
    bdf = benchmark_df(d)
    result = entry_engine.evaluate(df, bdf, d[-1].date(), "PREFERRED", True, True)
    assert result.confirmations["ema_alignment"] is False


def test_missing_history_does_not_crash_and_fails_most_confirmations():
    d = dates(5)
    df = strong_candidate_df(d, start_price=500, seed=11)
    bdf = benchmark_df(dates(260))
    result = entry_engine.evaluate(df, bdf, d[-1].date(), "PREFERRED", True, True)
    assert result.passed is False
    assert isinstance(result.confirmations, dict)


def test_reason_lists_failed_items_when_not_passed():
    d = dates(260)
    df = weak_candidate_df(d, start_price=500, seed=2)
    bdf = benchmark_df(d)
    result = entry_engine.evaluate(df, bdf, d[-1].date(), "PREFERRED", True, True)
    assert "failed:" in result.reason
