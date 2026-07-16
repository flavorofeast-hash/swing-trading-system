"""Transaction cost model tests -- every rate is a statutory or
broker-published fact (see src/backtest/config.py's citations); these
tests check the ARITHMETIC that combines them is correct, not the
rates themselves."""
import pytest

from src.backtest import config
from src.backtest.costs import buy_side_costs, sell_side_costs, round_trip_cost_pct, _brokerage


def test_brokerage_floored_at_minimum_for_tiny_order():
    # Rs 1000 order * 0.1% = Rs 1, below the Rs 5 floor.
    assert _brokerage(1000.0) == config.BROKERAGE_MIN_RS


def test_brokerage_capped_at_flat_cap_for_large_order():
    # Rs 1,000,000 order * 0.1% = Rs 1000, far above the Rs 20 cap.
    assert _brokerage(1_000_000.0) == config.BROKERAGE_FLAT_CAP_RS


def test_brokerage_pct_between_floor_and_cap():
    # Rs 10,000 order * 0.1% = Rs 10 -- between the Rs 5 floor and Rs 20 cap.
    order_value = 10_000.0
    expected = order_value * config.BROKERAGE_PCT_OF_ORDER
    assert config.BROKERAGE_MIN_RS < expected < config.BROKERAGE_FLAT_CAP_RS
    assert _brokerage(order_value) == pytest.approx(expected)


def test_buy_side_includes_stamp_duty_sell_side_does_not():
    order_value = 50_000.0
    buy = buy_side_costs(order_value)
    sell = sell_side_costs(order_value)
    assert buy.stamp_duty > 0
    assert sell.stamp_duty == 0


def test_sell_side_includes_dp_charge_buy_side_does_not():
    order_value = 50_000.0
    buy = buy_side_costs(order_value)
    sell = sell_side_costs(order_value)
    assert sell.dp_charge > 0
    assert buy.dp_charge == 0


def test_stt_charged_symmetrically_both_sides():
    order_value = 50_000.0
    buy = buy_side_costs(order_value)
    sell = sell_side_costs(order_value)
    assert buy.stt == pytest.approx(order_value * config.STT_PCT_PER_SIDE)
    assert sell.stt == pytest.approx(order_value * config.STT_PCT_PER_SIDE)


def test_gst_applies_only_to_brokerage_exchange_and_sebi_fee():
    order_value = 50_000.0
    buy = buy_side_costs(order_value)
    taxable_base = buy.brokerage + buy.exchange_txn_charge + buy.sebi_turnover_fee
    assert buy.gst == pytest.approx(taxable_base * config.GST_PCT)


def test_total_is_sum_of_all_components():
    order_value = 75_000.0
    buy = buy_side_costs(order_value)
    assert buy.total == pytest.approx(
        buy.brokerage + buy.stt + buy.exchange_txn_charge + buy.sebi_turnover_fee +
        buy.gst + buy.stamp_duty + buy.dp_charge
    )


def test_round_trip_cost_pct_is_positive_and_small():
    # A realistic swing trade's round-trip cost should be a small
    # fraction of the order value, not a rounding artifact of zero and
    # not an absurdly large fraction either.
    pct = round_trip_cost_pct(100_000.0)
    assert 0.0 < pct < 2.0


def test_round_trip_cost_pct_higher_for_small_orders():
    # Small orders are dominated by the flat Rs 5 brokerage floor and
    # Rs 20 DP charge, so their round-trip cost, as a percentage, must
    # be higher than a larger order's.
    small = round_trip_cost_pct(20_000.0)
    large = round_trip_cost_pct(500_000.0)
    assert small > large
