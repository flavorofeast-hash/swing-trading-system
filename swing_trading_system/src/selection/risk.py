"""The Risk Engine (M3). Independently computes entry, initial stop,
trailing-stop rule, three targets, risk%, expected reward, R:R, and
position size for one candidate.

CRITICAL DESIGN CONSTRAINT: the legacy MasterScreener (Phase 1 audit
finding, regression-locked by tests/test_indicators.py::
test_master_screener_risk_reward_is_NOT_a_constant, currently xfail)
computed targets as entry + 2*risk / 3*risk / 5*risk -- which
mathematically forces R:R to always equal exactly 2.0, no matter what
the chart actually looks like. That is not a risk calculation, it's a
tautology wearing one. This module computes stop and targets from two
independent sources of truth -- price structure (rolling highs/lows)
and volatility (ATR) -- and R:R falls out of that as a genuine,
varying result. Nothing in this file ever derives a target from the
stop distance.
"""
from dataclasses import replace
from datetime import date
from typing import Optional
import math
import pandas as pd

from src.selection import config
from src.selection import indicators as ind
from src.selection.models import RiskLevels


def compute_risk_levels(df: pd.DataFrame, as_of: date, capital: float,
                         position_size_multiplier: float = 1.0,
                         max_position_value: Optional[float] = None) -> Optional[RiskLevels]:
    """Returns None if there isn't enough history to compute a sane
    stop (callers should treat that as a rejection, not a crash)."""
    sliced = ind.slice_to_as_of(df, as_of)
    if len(sliced) < max(config.ATR_PERIOD, config.STRUCTURAL_STOP_LOOKBACK_DAYS) + 1:
        return None

    entry = float(sliced["close"].iloc[-1])
    if entry <= 0:
        return None
    atr = float(ind.compute_atr(sliced, config.ATR_PERIOD).iloc[-1])

    # --- Initial stop: the tighter (closer to entry) of a structural
    # support level and a volatility-based cap, so the stop respects
    # real chart structure when that's the more conservative choice,
    # but is never wider than a fixed multiple of ATR. ---
    structural_low = ind.rolling_low(sliced, config.STRUCTURAL_STOP_LOOKBACK_DAYS)
    structural_stop = structural_low * (1 - config.STRUCTURAL_STOP_BUFFER_PCT / 100) if structural_low else None
    atr_stop = entry - config.ATR_STOP_MULTIPLIER * atr

    candidates = [c for c in (structural_stop, atr_stop) if c is not None and c < entry]
    if not candidates:
        return None  # cannot place a sane stop below entry -- caller should reject
    initial_stop = max(candidates)

    risk_per_share = entry - initial_stop
    if risk_per_share <= 0:
        return None
    risk_pct = (risk_per_share / entry) * 100

    # --- Targets: independent structural resistance levels, falling
    # back to an ATR extension only when there's no usable structural
    # high above the prior target. Each window's high is computed
    # EXCLUDING today (exclude_last=True) -- otherwise, on a genuine
    # breakout day, today's own new high would trivially satisfy
    # "the 20-day high" and collapse target_1 to roughly the entry
    # price itself (near-zero reward for a stock that's actually
    # exactly the kind of setup this engine should be rewarding). Using
    # the prior high means: if there's real overhead resistance left in
    # that window, the target is "clear that level"; if the stock has
    # already cleared it (blue-sky breakout, no more resistance in that
    # window), the target is a volatility-based projection instead --
    # never "the level we already just broke through." ---
    targets = []
    prev_target = entry
    for window, atr_mult in zip(config.TARGET_WINDOWS_DAYS, config.TARGET_ATR_FALLBACK_MULTIPLIERS):
        structural_high = ind.rolling_high(sliced, window, exclude_last=True)
        fallback = entry + atr_mult * atr
        candidate = structural_high if (structural_high is not None and structural_high > prev_target) else fallback
        target = max(candidate, prev_target * 1.001)  # guarantee strictly increasing targets
        targets.append(target)
        prev_target = target
    target_1, target_2, target_3 = targets

    expected_reward_pct = sum(
        w * ((t - entry) / entry * 100) for w, t in zip(config.TARGET_EXIT_WEIGHTS, targets)
    )
    risk_reward_ratio = expected_reward_pct / risk_pct if risk_pct > 0 else 0.0

    trailing_stop_rule = (f"Chandelier exit: highest close since entry minus "
                           f"{config.TRAILING_STOP_ATR_MULTIPLIER}x ATR14 (re-evaluated each session, "
                           f"never below the initial stop)")

    # --- Position size ---
    risk_budget = capital * (config.RISK_PER_TRADE_PCT_OF_CAPITAL / 100) * position_size_multiplier
    shares = int(math.floor(risk_budget / risk_per_share)) if risk_per_share > 0 else 0
    position_size_value = shares * entry
    if max_position_value is not None and position_size_value > max_position_value:
        shares = int(math.floor(max_position_value / entry))
        position_size_value = shares * entry
    capital_at_risk = shares * risk_per_share

    return RiskLevels(
        entry=entry, initial_stop=initial_stop, trailing_stop_rule=trailing_stop_rule,
        target_1=target_1, target_2=target_2, target_3=target_3,
        risk_pct=risk_pct, expected_reward_pct=expected_reward_pct, risk_reward_ratio=risk_reward_ratio,
        position_size_shares=shares, position_size_value=position_size_value, capital_at_risk=capital_at_risk,
    )
