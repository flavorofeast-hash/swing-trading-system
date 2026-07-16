"""Execution simulation tests -- entry fills (next-session-open,
slippage, gap detection, zero-volume/liquidity misses, partial fills)
and exit fills (stop-before-target priority, gap vs intraday touch,
slippage direction)."""
import pytest

from src.backtest import config
from src.backtest.execution import simulate_entry, simulate_exit


def _row(open_, high=None, low=None, close=None, volume=1_000_000):
    return {"open": open_, "high": high if high is not None else open_,
            "low": low if low is not None else open_, "close": close if close is not None else open_,
            "volume": volume}


# ---------------------------------------------------------------------
# simulate_entry
# ---------------------------------------------------------------------

def test_entry_zero_volume_is_a_missed_entry():
    row = _row(open_=100.0, volume=0)
    fill = simulate_entry(row, reference_close=100.0, planned_shares=10)
    assert not fill.filled
    assert fill.missed
    assert "volume" in fill.missed_reason.lower()


def test_entry_zero_planned_shares_is_missed():
    row = _row(open_=100.0)
    fill = simulate_entry(row, reference_close=100.0, planned_shares=0)
    assert not fill.filled
    assert fill.missed


def test_entry_normal_day_applies_only_normal_slippage():
    # Open == reference close -> no gap -> only NORMAL_SLIPPAGE_PCT_PER_SIDE.
    row = _row(open_=100.0)
    fill = simulate_entry(row, reference_close=100.0, planned_shares=10)
    assert fill.filled
    expected = 100.0 * (1 + config.NORMAL_SLIPPAGE_PCT_PER_SIDE)
    assert fill.filled_price == pytest.approx(expected)
    assert fill.gap_pct == pytest.approx(0.0)


def test_entry_gap_open_applies_extra_slippage():
    # Reference close 100, gapped open at 102 -> gap_pct = 2% > 0.5% threshold.
    row = _row(open_=102.0)
    fill = simulate_entry(row, reference_close=100.0, planned_shares=10)
    assert fill.filled
    expected_slip = config.NORMAL_SLIPPAGE_PCT_PER_SIDE + config.GAP_OPEN_EXTRA_SLIPPAGE_PCT
    expected_price = 102.0 * (1 + expected_slip)
    assert fill.filled_price == pytest.approx(expected_price)
    assert fill.gap_pct == pytest.approx(2.0)


def test_entry_small_gap_below_threshold_does_not_add_extra_slippage():
    # gap_pct = 0.3% < 0.5% threshold -> normal slippage only.
    row = _row(open_=100.3)
    fill = simulate_entry(row, reference_close=100.0, planned_shares=10)
    expected_price = 100.3 * (1 + config.NORMAL_SLIPPAGE_PCT_PER_SIDE)
    assert fill.filled_price == pytest.approx(expected_price)


def test_entry_partial_fill_when_participation_cap_binds():
    # Volume 1000, cap 10% -> max 100 shares fillable, but 500 planned.
    row = _row(open_=100.0, volume=1000)
    fill = simulate_entry(row, reference_close=100.0, planned_shares=500)
    assert fill.filled
    assert fill.partial_fill
    assert fill.filled_shares == int(1000 * config.MAX_PARTICIPATION_PCT_OF_SESSION_VOLUME)


def test_entry_full_fill_when_participation_cap_does_not_bind():
    row = _row(open_=100.0, volume=1_000_000)
    fill = simulate_entry(row, reference_close=100.0, planned_shares=50)
    assert fill.filled
    assert not fill.partial_fill
    assert fill.filled_shares == 50


def test_entry_invalid_open_price_is_missed():
    row = _row(open_=0.0)
    fill = simulate_entry(row, reference_close=100.0, planned_shares=10)
    assert not fill.filled
    assert fill.missed


# ---------------------------------------------------------------------
# simulate_exit
# ---------------------------------------------------------------------

def test_exit_none_row_not_filled():
    assert not simulate_exit(None, stop_level=90.0, targets={"TARGET_1": 110.0}).filled


def test_exit_zero_volume_session_not_filled():
    row = _row(open_=100.0, high=105.0, low=95.0, volume=0)
    assert not simulate_exit(row, stop_level=90.0, targets={"TARGET_1": 110.0}).filled


def test_exit_gap_down_through_stop_fills_at_open_not_stop_level():
    # Prior stop is 90, but session gaps down and opens at 85 -- a real
    # gap-down loss, filled at the actual open, not the theoretical stop.
    row = _row(open_=85.0, high=86.0, low=83.0)
    fill = simulate_exit(row, stop_level=90.0, targets={"TARGET_1": 110.0})
    assert fill.filled
    assert fill.reason == "STOP_LOSS"
    assert fill.gapped
    assert fill.filled_price == pytest.approx(85.0)


def test_exit_intraday_stop_touch_fills_with_slippage_below_stop():
    # Opens above the stop, but the low touches it intraday.
    row = _row(open_=95.0, high=96.0, low=88.0)
    fill = simulate_exit(row, stop_level=90.0, targets={"TARGET_1": 110.0})
    assert fill.filled
    assert fill.reason == "STOP_LOSS"
    assert not fill.gapped
    expected = 90.0 * (1 - config.NORMAL_SLIPPAGE_PCT_PER_SIDE)
    assert fill.filled_price == pytest.approx(expected)


def test_exit_stop_takes_priority_over_target_same_session():
    # A session whose low clears the stop AND whose high clears the
    # target must exit via the stop -- a real trader's stop order would
    # have executed before price could later reach the target that day.
    row = _row(open_=95.0, high=115.0, low=88.0)
    fill = simulate_exit(row, stop_level=90.0, targets={"TARGET_1": 110.0})
    assert fill.reason == "STOP_LOSS"


def test_exit_gap_up_through_target_fills_at_open():
    row = _row(open_=112.0, high=113.0, low=111.0)
    fill = simulate_exit(row, stop_level=90.0, targets={"TARGET_1": 110.0})
    assert fill.filled
    assert fill.reason == "TARGET_1"
    assert fill.gapped
    assert fill.filled_price == pytest.approx(112.0)


def test_exit_intraday_target_touch_fills_with_slippage_below_target():
    row = _row(open_=100.0, high=111.0, low=99.0)
    fill = simulate_exit(row, stop_level=90.0, targets={"TARGET_1": 110.0})
    assert fill.filled
    assert fill.reason == "TARGET_1"
    assert not fill.gapped
    expected = 110.0 * (1 - config.NORMAL_SLIPPAGE_PCT_PER_SIDE)
    assert fill.filled_price == pytest.approx(expected)


def test_exit_nearest_target_checked_before_farther_target():
    row = _row(open_=100.0, high=125.0, low=99.0)
    fill = simulate_exit(row, stop_level=90.0, targets={"TARGET_1": 110.0, "TARGET_2": 120.0})
    assert fill.reason == "TARGET_1"


def test_exit_no_level_touched_not_filled():
    row = _row(open_=100.0, high=105.0, low=95.0)
    fill = simulate_exit(row, stop_level=90.0, targets={"TARGET_1": 110.0})
    assert not fill.filled


def test_exit_none_target_level_is_skipped_without_error():
    row = _row(open_=100.0, high=125.0, low=99.0)
    fill = simulate_exit(row, stop_level=90.0, targets={"TARGET_1": None, "TARGET_2": 120.0})
    assert fill.filled
    assert fill.reason == "TARGET_2"
