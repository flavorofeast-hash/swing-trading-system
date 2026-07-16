"""Execution simulation: turns a strategy decision (enter at the next
session, exit if this stop/target is touched) into an actual fill
price, honoring gap opens, missed entries, and partial fills. This is
the "Realistic Execution" half of M4 -- it has no opinion on WHICH
stock to trade (that is entirely the Regime/Sector/Selection engines'
job); it only decides what price and quantity would really have been
achieved once that decision was made.
"""
from dataclasses import dataclass
from typing import Optional

from src.backtest import config


@dataclass
class EntryFill:
    filled: bool
    filled_price: float = 0.0
    filled_shares: int = 0
    partial_fill: bool = False
    missed: bool = False
    missed_reason: str = ""
    gap_pct: float = 0.0


@dataclass
class ExitFill:
    filled: bool
    filled_price: float = 0.0
    reason: str = ""
    gapped: bool = False


def simulate_entry(next_session_row, reference_close: float, planned_shares: int) -> EntryFill:
    """A recommendation generated from session T's closing data is
    acted on at session T+1's open -- never at T's own close, which
    would be look-ahead (the signal literally could not have been
    known until after that close printed)."""
    if planned_shares <= 0:
        return EntryFill(filled=False, missed=True, missed_reason="Zero planned shares")

    volume = float(next_session_row.get("volume", 0) or 0)
    if config.ZERO_VOLUME_SESSION_IS_A_MISSED_ENTRY and volume <= 0:
        return EntryFill(filled=False, missed=True, missed_reason="Zero-volume session (halt/no-quote)")

    open_price = float(next_session_row["open"])
    if open_price <= 0:
        return EntryFill(filled=False, missed=True, missed_reason="Invalid open price")

    gap_pct = (open_price - reference_close) / reference_close * 100 if reference_close else 0.0

    # Slippage always works against the trader on entry (buying):
    # normal-day slippage, plus an extra penalty if the open itself
    # already gapped away from the reference close (a genuine gap
    # open, not just ordinary noise).
    slip = config.NORMAL_SLIPPAGE_PCT_PER_SIDE
    if abs(gap_pct) > 0.5:
        slip += config.GAP_OPEN_EXTRA_SLIPPAGE_PCT
    filled_price = open_price * (1 + slip)

    max_shares_by_liquidity = int(volume * config.MAX_PARTICIPATION_PCT_OF_SESSION_VOLUME)
    filled_shares = min(planned_shares, max_shares_by_liquidity) if max_shares_by_liquidity > 0 else planned_shares
    partial = filled_shares < planned_shares
    if filled_shares <= 0:
        return EntryFill(filled=False, missed=True, missed_reason="Session liquidity too thin to fill any shares",
                          gap_pct=gap_pct)

    return EntryFill(filled=True, filled_price=filled_price, filled_shares=filled_shares,
                      partial_fill=partial, gap_pct=gap_pct)


def simulate_exit(session_row, stop_level: float, targets: dict) -> ExitFill:
    """targets is an ordered dict-like of {reason: level}, e.g.
    {"TARGET_1": t1, "TARGET_2": t2, "TARGET_3": t3}, checked in order
    so the nearest target takes priority over farther ones on a single
    session. Stop-loss is checked first: a session that gaps down
    through the stop is a real loss regardless of whether it also
    would have cleared a target on paper."""
    if session_row is None:
        return ExitFill(filled=False)

    volume = float(session_row.get("volume", 0) or 0)
    if config.ZERO_VOLUME_SESSION_IS_A_MISSED_ENTRY and volume <= 0:
        return ExitFill(filled=False)

    open_ = float(session_row["open"])
    high = float(session_row["high"])
    low = float(session_row["low"])

    # Stop-loss, gap-down case: the session opens at or below the stop.
    if config.GAP_FILL_AT_OPEN_WHEN_LEVEL_ALREADY_CLEARED and open_ <= stop_level:
        return ExitFill(filled=True, filled_price=open_, reason="STOP_LOSS", gapped=True)
    # Stop-loss, intraday case.
    if low <= stop_level:
        fill = stop_level * (1 - config.NORMAL_SLIPPAGE_PCT_PER_SIDE)
        return ExitFill(filled=True, filled_price=fill, reason="STOP_LOSS", gapped=False)

    # Targets, nearest first.
    for reason, level in targets.items():
        if level is None:
            continue
        if config.GAP_FILL_AT_OPEN_WHEN_LEVEL_ALREADY_CLEARED and open_ >= level:
            return ExitFill(filled=True, filled_price=open_, reason=reason, gapped=True)
        if high >= level:
            fill = level * (1 - config.NORMAL_SLIPPAGE_PCT_PER_SIDE)
            return ExitFill(filled=True, filled_price=fill, reason=reason, gapped=False)

    return ExitFill(filled=False)
