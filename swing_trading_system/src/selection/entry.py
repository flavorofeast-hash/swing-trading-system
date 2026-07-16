"""The Entry Confirmation Engine (M3): a final checklist applied to
the top-ranked survivors of the filter pipeline, before a candidate is
allowed to become a TradeRecommendation. This is deliberately a
separate, stricter gate from the filter pipeline (stages 1-9) -- a
stock can pass every filter stage on average conditions and still lack
enough simultaneous confirmation to justify an entry today; requiring
most (not all) of the checklist items tolerates one ambiguous
indicator without tolerating a genuinely weak signal.
"""
from dataclasses import dataclass, field
from datetime import date
from typing import Dict, Optional, Tuple
import pandas as pd

from src.selection import config
from src.selection import indicators as ind


@dataclass
class EntryConfirmationResult:
    confirmations: Dict[str, bool] = field(default_factory=dict)
    passed: bool = False
    reason: str = ""


def evaluate(df: pd.DataFrame, benchmark_df: pd.DataFrame, as_of: date,
             sector_status: Optional[str], sector_ranking_available: bool,
             regime_allow_new_buys: bool) -> EntryConfirmationResult:
    sliced = ind.slice_to_as_of(df, as_of)
    bench = ind.slice_to_as_of(benchmark_df, as_of)
    confirmations: Dict[str, bool] = {}

    has_ema_history = len(sliced) >= config.TREND_EMA_HISTORY_DAYS
    if has_ema_history:
        close = sliced["close"]
        ema50, ema200 = ind.compute_ema(close, 50), ind.compute_ema(close, 200)
        adx = ind.compute_adx(sliced, 14).iloc[-1]
        last_close = close.iloc[-1]
        confirmations["ema_alignment"] = bool(last_close > ema50.iloc[-1] > ema200.iloc[-1])
        confirmations["adx_trending"] = bool(adx >= config.TREND_MIN_ADX)
    else:
        confirmations["ema_alignment"] = False
        confirmations["adx_trending"] = False

    high_20_prior = ind.rolling_high(sliced, 20, exclude_last=True)
    last_close = float(sliced["close"].iloc[-1]) if len(sliced) else None
    confirmations["breakout_confirmation"] = bool(
        high_20_prior is not None and last_close is not None and last_close > high_20_prior)

    high_60_prior = ind.rolling_high(sliced, 60, exclude_last=True)
    confirmations["above_support_resistance_level"] = bool(
        high_60_prior is not None and last_close is not None and last_close > high_60_prior)

    if len(sliced) >= config.VOLUME_CONFIRMATION_LOOKBACK_DAYS + 1:
        avg_vol = sliced["volume"].iloc[-(config.VOLUME_CONFIRMATION_LOOKBACK_DAYS + 1):-1].mean()
        last_vol = sliced["volume"].iloc[-1]
        ratio = last_vol / avg_vol if avg_vol > 0 else 0.0
        confirmations["volume_expansion"] = bool(ratio >= config.VOLUME_CONFIRMATION_MIN_RATIO)
    else:
        confirmations["volume_expansion"] = False

    if len(sliced) >= config.ATR_PERIOD + 1 and last_close and last_close > 0:
        atr = ind.compute_atr(sliced, config.ATR_PERIOD).iloc[-1]
        atr_pct = (atr / last_close) * 100
        confirmations["atr_workable"] = bool(config.VOLATILITY_ATR_PCT_MIN <= atr_pct <= config.VOLATILITY_ATR_PCT_MAX)
    else:
        confirmations["atr_workable"] = False

    rs = ind.blended_relative_strength(sliced, bench, config.RS_WINDOW_WEIGHTS)
    confirmations["relative_strength_positive"] = bool(rs is not None and rs > config.RS_MIN_BLENDED_SCORE)

    if not sector_ranking_available:
        confirmations["sector_confirmation"] = True  # data gap, not treated as a failure -- see filters.sector_approval
    else:
        confirmations["sector_confirmation"] = bool(sector_status in config.ALLOWED_SECTOR_STATUSES)

    confirmations["market_confirmation"] = bool(regime_allow_new_buys)

    passed_count = sum(1 for v in confirmations.values() if v)
    total = len(confirmations)
    passed = passed_count >= config.ENTRY_MIN_CONFIRMATIONS
    reason = (f"{passed_count}/{total} confirmations "
              f"(need {config.ENTRY_MIN_CONFIRMATIONS})")
    if not passed:
        failed_items = [k for k, v in confirmations.items() if not v]
        reason += f" -- failed: {', '.join(failed_items)}"

    return EntryConfirmationResult(confirmations=confirmations, passed=passed, reason=reason)
