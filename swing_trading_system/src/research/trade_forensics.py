"""M4.5 per-trade forensics: for every closed trade, determine whether
the regime, sector, trend, momentum, volume, relative strength,
volatility, liquidity, or risk:reward were weak at entry (straight
from Trade.dimension_scores_at_entry -- M4's own instrumentation
addition, sourced unmodified from M3's scoring engine), and whether
the stop was too tight or the target unrealistic (from real OHLC
Maximum Adverse/Favorable Excursion during the hold, plus a forward
look past stop-outs to see whether price would have reached Target 1
shortly after being stopped out -- a "whipsaw" signature).

This module is PURE ANALYSIS: it queries the real daily_ohlcv table
read-only and reads already-closed Trade records; it does not call,
modify, or duplicate any M2/M3/M4 filter, scoring, or execution logic,
per M4.5's explicit "do not modify the strategy" mandate.
"""
from dataclasses import dataclass, field
from datetime import date, timedelta
from typing import Dict, List, Optional

import pandas as pd

from src.backtest.models import Trade
from src.utils.database_models import get_session, DailyOHLCV

# How many sessions past a stop-out to look forward for a would-be
# Target 1 hit -- long enough to catch a near-term whipsaw, short
# enough to still be a plausible "the stop was simply too tight"
# story rather than "the stock eventually recovered months later,
# which says nothing about this specific stop placement."
FORWARD_LOOKFORWARD_SESSIONS = 10


@dataclass
class TradeForensicRecord:
    symbol: str
    entry_date: date
    exit_date: date
    net_pnl: float
    is_win: bool
    exit_reason: str
    holding_days: int
    entry_gap_pct: float
    regime_at_entry: str
    sector: str
    composite_score_at_entry: float
    confidence_at_entry: int
    dimension_scores: Dict[str, float]
    mae_pct: float                     # max adverse excursion during the hold, % of entry price
    mfe_pct: float                     # max favorable excursion during the hold, % of entry price
    pct_progress_to_target1: float     # how far the highest high got toward target_1 (100=reached, <0=never even approached)
    would_have_hit_target_within_lookforward: Optional[bool] = None   # only computed for STOP_LOSS exits
    sessions_to_would_be_target: Optional[int] = None
    weak_dimensions: List[str] = field(default_factory=list)   # dimensions scoring < 50 at entry


def _fetch_price_window(symbol: str, start: date, end: date) -> pd.DataFrame:
    session = get_session()
    try:
        rows = (session.query(DailyOHLCV)
                .filter(DailyOHLCV.symbol == symbol, DailyOHLCV.date >= start, DailyOHLCV.date <= end)
                .order_by(DailyOHLCV.date).all())
    finally:
        session.close()
    return pd.DataFrame([{"date": r.date, "open": float(r.open or 0), "high": float(r.high or 0),
                           "low": float(r.low or 0), "close": float(r.close or 0), "volume": float(r.volume or 0)}
                         for r in rows])


def analyze_trade(trade: Trade, lookforward_sessions: int = FORWARD_LOOKFORWARD_SESSIONS,
                   price_fetcher=_fetch_price_window) -> TradeForensicRecord:
    # Calendar-day buffer generous enough to cover `lookforward_sessions`
    # trading sessions even across weekends/holidays.
    forward_end = trade.exit_date + timedelta(days=int(lookforward_sessions * 1.6) + 5)
    df = price_fetcher(trade.symbol, trade.entry_date, forward_end)

    hold_df = df[(df["date"] >= trade.entry_date) & (df["date"] <= trade.exit_date)] if not df.empty else df
    if not hold_df.empty:
        lowest_low = float(hold_df["low"].min())
        highest_high = float(hold_df["high"].max())
        mae_pct = (trade.entry_price - lowest_low) / trade.entry_price * 100 if trade.entry_price else 0.0
        mfe_pct = (highest_high - trade.entry_price) / trade.entry_price * 100 if trade.entry_price else 0.0
        target_distance = trade.target_1 - trade.entry_price
        pct_progress = ((highest_high - trade.entry_price) / target_distance * 100) if target_distance > 0 else 0.0
    else:
        mae_pct = mfe_pct = pct_progress = 0.0

    would_have_hit = None
    sessions_to = None
    if trade.exit_reason == "STOP_LOSS" and not df.empty:
        after_df = df[df["date"] > trade.exit_date].head(lookforward_sessions)
        would_have_hit = False
        for i, row in enumerate(after_df.itertuples(), start=1):
            if row.high >= trade.target_1:
                would_have_hit = True
                sessions_to = i
                break

    weak = sorted(name for name, score in trade.dimension_scores_at_entry.items() if score < 50.0)

    return TradeForensicRecord(
        symbol=trade.symbol, entry_date=trade.entry_date, exit_date=trade.exit_date,
        net_pnl=trade.net_pnl, is_win=trade.is_win, exit_reason=trade.exit_reason,
        holding_days=trade.holding_days, entry_gap_pct=trade.entry_gap_pct,
        regime_at_entry=trade.regime_at_entry, sector=trade.sector,
        composite_score_at_entry=trade.composite_score_at_entry, confidence_at_entry=trade.confidence_at_entry,
        dimension_scores=dict(trade.dimension_scores_at_entry),
        mae_pct=mae_pct, mfe_pct=mfe_pct, pct_progress_to_target1=pct_progress,
        would_have_hit_target_within_lookforward=would_have_hit, sessions_to_would_be_target=sessions_to,
        weak_dimensions=weak,
    )


def analyze_all_trades(trades: List[Trade], price_fetcher=_fetch_price_window) -> List[TradeForensicRecord]:
    return [analyze_trade(t, price_fetcher=price_fetcher) for t in trades]


def summarize_stop_whipsaws(records: List[TradeForensicRecord]) -> Dict[str, float]:
    """Of the STOP_LOSS exits, how many would have hit Target 1 within
    the lookforward window had the stop simply not triggered -- direct
    evidence for "was the stop too tight" at the aggregate level."""
    stopped = [r for r in records if r.exit_reason == "STOP_LOSS"]
    if not stopped:
        return {"stop_loss_trades": 0, "would_have_hit_target_pct": 0.0, "avg_sessions_to_target": 0.0}
    whipsaws = [r for r in stopped if r.would_have_hit_target_within_lookforward]
    avg_sessions = (sum(r.sessions_to_would_be_target for r in whipsaws) / len(whipsaws)) if whipsaws else 0.0
    return {
        "stop_loss_trades": len(stopped),
        "would_have_hit_target_count": len(whipsaws),
        "would_have_hit_target_pct": len(whipsaws) / len(stopped) * 100,
        "avg_sessions_to_target": avg_sessions,
    }


def summarize_weak_dimensions(records: List[TradeForensicRecord]) -> Dict[str, Dict[str, int]]:
    """For losers and winners separately, how often was each dimension
    weak (<50) at entry -- the raw counts behind the feature-importance
    and false-positive sections."""
    out = {"losers": {}, "winners": {}}
    for r in records:
        bucket = "winners" if r.is_win else "losers"
        for dim in r.weak_dimensions:
            out[bucket][dim] = out[bucket].get(dim, 0) + 1
    return out
