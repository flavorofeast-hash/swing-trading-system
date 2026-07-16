"""Trade forensics tests -- MAE/MFE and whipsaw detection against a
hand-constructed synthetic price series (via a mock price_fetcher, so
this suite never touches the real database), plus weak-dimension
tagging from Trade.dimension_scores_at_entry."""
from datetime import date, timedelta

import pandas as pd
import pytest

from src.research.trade_forensics import analyze_trade, analyze_all_trades, summarize_stop_whipsaws, summarize_weak_dimensions
from tests.backtest.scenario_helpers import make_trade


def _fake_fetcher(price_map):
    """price_map: {date: (open, high, low, close)} -> a price_fetcher(symbol, start, end)."""
    def fetcher(symbol, start, end):
        rows = [{"date": d, "open": o, "high": h, "low": l, "close": c, "volume": 1_000_000.0}
                for d, (o, h, l, c) in price_map.items() if start <= d <= end]
        return pd.DataFrame(rows).sort_values("date").reset_index(drop=True) if rows else pd.DataFrame()
    return fetcher


def test_mae_mfe_computed_from_hold_window():
    entry, exit_ = date(2024, 1, 1), date(2024, 1, 5)
    price_map = {
        date(2024, 1, 1): (100, 101, 99, 100),
        date(2024, 1, 2): (100, 108, 98, 105),   # MFE candidate: high 108
        date(2024, 1, 3): (105, 106, 92, 95),
        date(2024, 1, 5): (95, 96, 90, 90),      # exit day -- also the MAE candidate: low 90
    }
    trade = make_trade(symbol="AAA", entry_date=entry, exit_date=exit_, entry_price=100.0,
                        exit_price=90.0, target_1=120.0, exit_reason="STOP_LOSS")
    record = analyze_trade(trade, price_fetcher=_fake_fetcher(price_map))
    # The hold window includes the exit day itself (the day the stop was
    # actually touched), so the lowest low across the whole window -- not
    # just the days before exit -- is the correct MAE reference point.
    assert record.mae_pct == pytest.approx((100 - 90) / 100 * 100)
    assert record.mfe_pct == pytest.approx((108 - 100) / 100 * 100)


def test_pct_progress_to_target_full_when_target_reached():
    entry, exit_ = date(2024, 1, 1), date(2024, 1, 3)
    price_map = {
        date(2024, 1, 1): (100, 101, 99, 100),
        date(2024, 1, 3): (100, 120, 99, 118),   # high reaches target exactly
    }
    trade = make_trade(symbol="AAA", entry_date=entry, exit_date=exit_, entry_price=100.0,
                        exit_price=118.0, target_1=120.0, exit_reason="TARGET_1")
    record = analyze_trade(trade, price_fetcher=_fake_fetcher(price_map))
    assert record.pct_progress_to_target1 == pytest.approx(100.0)


def test_whipsaw_detected_when_price_recovers_after_stop():
    entry, exit_ = date(2024, 1, 1), date(2024, 1, 3)
    price_map = {
        date(2024, 1, 1): (100, 101, 99, 100),
        date(2024, 1, 3): (95, 96, 89, 90),        # stopped out here
        date(2024, 1, 4): (91, 105, 90, 104),      # next session: high clears target_1=100
    }
    trade = make_trade(symbol="AAA", entry_date=entry, exit_date=exit_, entry_price=100.0,
                        exit_price=90.0, target_1=100.0, exit_reason="STOP_LOSS")
    record = analyze_trade(trade, price_fetcher=_fake_fetcher(price_map), lookforward_sessions=5)
    assert record.would_have_hit_target_within_lookforward is True
    assert record.sessions_to_would_be_target == 1


def test_no_whipsaw_when_price_never_recovers():
    entry, exit_ = date(2024, 1, 1), date(2024, 1, 3)
    price_map = {
        date(2024, 1, 1): (100, 101, 99, 100),
        date(2024, 1, 3): (95, 96, 89, 90),
        date(2024, 1, 4): (89, 91, 85, 88),
        date(2024, 1, 5): (88, 90, 84, 87),
    }
    trade = make_trade(symbol="AAA", entry_date=entry, exit_date=exit_, entry_price=100.0,
                        exit_price=90.0, target_1=150.0, exit_reason="STOP_LOSS")
    record = analyze_trade(trade, price_fetcher=_fake_fetcher(price_map), lookforward_sessions=5)
    assert record.would_have_hit_target_within_lookforward is False
    assert record.sessions_to_would_be_target is None


def test_whipsaw_not_computed_for_non_stop_loss_exits():
    entry, exit_ = date(2024, 1, 1), date(2024, 1, 3)
    price_map = {date(2024, 1, 1): (100, 101, 99, 100), date(2024, 1, 3): (105, 110, 104, 108)}
    trade = make_trade(symbol="AAA", entry_date=entry, exit_date=exit_, entry_price=100.0,
                        exit_price=108.0, target_1=110.0, exit_reason="TARGET_1")
    record = analyze_trade(trade, price_fetcher=_fake_fetcher(price_map))
    assert record.would_have_hit_target_within_lookforward is None


def test_weak_dimensions_flagged_below_fifty():
    trade = make_trade(dimension_scores_at_entry={"trend": 80.0, "volatility": 30.0, "liquidity": 49.9})
    record = analyze_trade(trade, price_fetcher=_fake_fetcher({}))
    assert set(record.weak_dimensions) == {"volatility", "liquidity"}


def test_empty_price_data_does_not_crash():
    trade = make_trade(symbol="ZZZ")
    record = analyze_trade(trade, price_fetcher=_fake_fetcher({}))
    assert record.mae_pct == 0.0
    assert record.mfe_pct == 0.0


def test_summarize_stop_whipsaws_aggregates_correctly():
    entry = date(2024, 1, 1)
    price_map_hit = {
        date(2024, 1, 1): (100, 101, 99, 100), date(2024, 1, 3): (95, 96, 89, 90),
        date(2024, 1, 4): (91, 150, 90, 149),
    }
    price_map_miss = {
        date(2024, 1, 1): (100, 101, 99, 100), date(2024, 1, 3): (95, 96, 89, 90),
        date(2024, 1, 4): (89, 91, 85, 88),
    }
    t1 = make_trade(symbol="A", entry_date=entry, exit_date=date(2024, 1, 3), entry_price=100.0,
                     exit_price=90.0, target_1=140.0, exit_reason="STOP_LOSS")
    t2 = make_trade(symbol="B", entry_date=entry, exit_date=date(2024, 1, 3), entry_price=100.0,
                     exit_price=90.0, target_1=140.0, exit_reason="STOP_LOSS")
    r1 = analyze_trade(t1, price_fetcher=_fake_fetcher(price_map_hit), lookforward_sessions=5)
    r2 = analyze_trade(t2, price_fetcher=_fake_fetcher(price_map_miss), lookforward_sessions=5)
    summary = summarize_stop_whipsaws([r1, r2])
    assert summary["stop_loss_trades"] == 2
    assert summary["would_have_hit_target_count"] == 1
    assert summary["would_have_hit_target_pct"] == pytest.approx(50.0)


def test_summarize_weak_dimensions_splits_winners_losers():
    t1 = make_trade(exit_price=90, entry_price=100, shares=10, entry_costs=0, exit_costs=0,
                     dimension_scores_at_entry={"volatility": 20.0})
    t2 = make_trade(exit_price=110, entry_price=100, shares=10, entry_costs=0, exit_costs=0,
                     dimension_scores_at_entry={"liquidity": 30.0})
    r1 = analyze_trade(t1, price_fetcher=_fake_fetcher({}))
    r2 = analyze_trade(t2, price_fetcher=_fake_fetcher({}))
    summary = summarize_weak_dimensions([r1, r2])
    assert summary["losers"] == {"volatility": 1}
    assert summary["winners"] == {"liquidity": 1}
