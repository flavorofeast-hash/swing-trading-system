"""Transaction cost model for Indian equity delivery trades. Every
rate is a config.py constant (see its citations) -- this module only
combines them, it never hardcodes a rate itself, for the same reason
M2/M3 never hardcode a threshold outside their config.py: a rate
change (a new SEBI circular, a broker's fee change) should be a
one-line edit here, not a hunt through the engine.
"""
from dataclasses import dataclass

from src.backtest import config


@dataclass
class CostBreakdown:
    brokerage: float
    stt: float
    exchange_txn_charge: float
    sebi_turnover_fee: float
    gst: float
    stamp_duty: float
    dp_charge: float

    @property
    def total(self) -> float:
        return (self.brokerage + self.stt + self.exchange_txn_charge +
                self.sebi_turnover_fee + self.gst + self.stamp_duty + self.dp_charge)


def _brokerage(order_value: float) -> float:
    if order_value <= 0:
        return 0.0
    return max(config.BROKERAGE_MIN_RS, min(config.BROKERAGE_FLAT_CAP_RS, order_value * config.BROKERAGE_PCT_OF_ORDER))


def buy_side_costs(order_value: float) -> CostBreakdown:
    """Costs incurred entering a delivery position. Stamp duty applies
    only on the buy side; DP charges apply only on the sell side."""
    if order_value <= 0:
        return CostBreakdown(0, 0, 0, 0, 0, 0, 0)
    brokerage = _brokerage(order_value)
    stt = order_value * config.STT_PCT_PER_SIDE
    exchange_txn = order_value * config.EXCHANGE_TXN_CHARGE_PCT_PER_SIDE
    sebi_fee = order_value * config.SEBI_TURNOVER_FEE_PCT_PER_SIDE
    gst = config.GST_PCT * (brokerage + exchange_txn + sebi_fee)
    stamp_duty = order_value * config.STAMP_DUTY_PCT_BUY_SIDE
    return CostBreakdown(brokerage, stt, exchange_txn, sebi_fee, gst, stamp_duty, 0.0)


def sell_side_costs(order_value: float) -> CostBreakdown:
    """Costs incurred exiting a delivery position. DP charges are a
    flat per-ISIN, per-sell-day charge (not scaled by quantity or
    value) -- applied once per exit here since this model treats each
    trade's exit as one sell-day event."""
    if order_value <= 0:
        return CostBreakdown(0, 0, 0, 0, 0, 0, 0)
    brokerage = _brokerage(order_value)
    stt = order_value * config.STT_PCT_PER_SIDE
    exchange_txn = order_value * config.EXCHANGE_TXN_CHARGE_PCT_PER_SIDE
    sebi_fee = order_value * config.SEBI_TURNOVER_FEE_PCT_PER_SIDE
    gst = config.GST_PCT * (brokerage + exchange_txn + sebi_fee)
    dp_charge = config.DP_CHARGE_PER_SELL_RS * (1 + config.DP_CHARGE_GST_PCT)
    return CostBreakdown(brokerage, stt, exchange_txn, sebi_fee, gst, 0.0, dp_charge)


def round_trip_cost_pct(order_value: float) -> float:
    """Total cost (entry + exit) as a % of order value, for a
    round-trip trade of exactly this size on both legs -- useful for
    quick sanity checks and for the design doc's worked example."""
    if order_value <= 0:
        return 0.0
    total = buy_side_costs(order_value).total + sell_side_costs(order_value).total
    return total / order_value * 100
