"""Confirmation Engine -- Entry Engine V2 (design blueprint Section 5).
A compression (or pullback) candidate additionally needs structural /
participation confirmation before it becomes an entry. Reuses
src.selection.scoring's breakout_quality_score and momentum_score
calculations directly -- the same formulas V1 already validated --
passed in by the caller (src/entry_v2/engine.py) as already-computed
DimensionScore objects; only their ROLE changes here, from a minor
weighted-score input (V1) to a first-class confirmation gate (V2), per
Section 10's "Modify" verdict on those two dimensions. This module
never recomputes them independently, so there is exactly one formula
for each in the whole codebase.
"""
from dataclasses import dataclass, field
from datetime import date
from typing import Dict, Optional, Tuple
import pandas as pd

from src.entry_v2 import config as v2_config
from src.entry_v2.compression import compute_compression, CompressionResult
from src.selection import indicators as ind


@dataclass
class ConfirmationResult:
    confirmations: Dict[str, bool] = field(default_factory=dict)
    confirmation_quality_score: float = 50.0
    passed: bool = False
    reason: str = ""


def support_retest(df: pd.DataFrame, as_of: date) -> bool:
    """Was there a breakout above a prior resistance level within the
    lookback window, followed by the most recent close settling back to
    within SUPPORT_RETEST_TOLERANCE_PCT of that level (a retest of it
    as new support) without closing meaningfully back below it? (design
    blueprint Model 3.8)"""
    sliced = ind.slice_to_as_of(df, as_of)
    lb = v2_config.SUPPORT_RETEST_LOOKBACK_DAYS
    prior_lb = v2_config.SUPPORT_RETEST_PRIOR_HIGH_LOOKBACK_DAYS
    if len(sliced) < lb + prior_lb:
        return False
    window = sliced.tail(lb)
    pre_window = sliced.iloc[:-lb]
    if pre_window.empty:
        return False
    prior_high = float(pre_window["high"].tail(prior_lb).max())
    if prior_high <= 0:
        return False
    broke_out = bool((window["close"] > prior_high).any())
    if not broke_out:
        return False
    last_close = float(window["close"].iloc[-1])
    tolerance = prior_high * (v2_config.SUPPORT_RETEST_TOLERANCE_PCT / 100)
    within_tolerance = abs(last_close - prior_high) <= tolerance
    held_above = last_close >= (prior_high - tolerance)
    return bool(within_tolerance and held_above)


def base_formation(df: pd.DataFrame, as_of: date, exclude_last: bool = False) -> bool:
    """Is the compression embedded in a coherent multi-session base
    (>= BASE_FORMATION_MIN_COMPRESSED_SESSIONS), not just a brief
    pause? (design blueprint Section 3.5 / 5). Standalone convenience
    wrapper for direct testing/use; src/entry_v2/engine.py instead
    reuses its own already-computed CompressionResult via
    evaluate_compression_pathway's compression_result parameter, to
    avoid computing the same rolling percentiles twice."""
    comp = compute_compression(df, as_of, exclude_last=exclude_last)
    return bool(comp.available and comp.sessions_compressed >= v2_config.BASE_FORMATION_MIN_COMPRESSED_SESSIONS)


def higher_low(df: pd.DataFrame, as_of: date) -> bool:
    """Trend-structure confirmation for the Pullback pathway: is the
    most recent swing low higher than the swing low before it? (design
    blueprint Section 5)"""
    sliced = ind.slice_to_as_of(df, as_of)
    lb, prior_lb = v2_config.HIGHER_LOW_LOOKBACK_DAYS, v2_config.HIGHER_LOW_PRIOR_LOOKBACK_DAYS
    if len(sliced) < lb + prior_lb:
        return False
    recent_low = float(sliced["low"].tail(lb).min())
    prior_low = float(sliced["low"].iloc[:-lb].tail(prior_lb).min())
    return bool(recent_low > prior_low)


def higher_high(df: pd.DataFrame, as_of: date) -> bool:
    """Secondary trend-structure confirmation: has the prior swing high
    been cleared, confirming continuation? (design blueprint Section 5)"""
    sliced = ind.slice_to_as_of(df, as_of)
    lb, prior_lb = v2_config.HIGHER_LOW_LOOKBACK_DAYS, v2_config.HIGHER_LOW_PRIOR_LOOKBACK_DAYS
    if len(sliced) < lb + prior_lb:
        return False
    recent_high = float(sliced["high"].tail(lb).max())
    prior_high = float(sliced["high"].iloc[:-lb].tail(prior_lb).max())
    return bool(recent_high > prior_high)


def pullback_eligible(df: pd.DataFrame, as_of: date) -> Tuple[bool, Optional[float], str]:
    """Model 3.1: a shallow retracement from a recent swing high. This
    checks retracement depth only -- the trend-context requirement
    (must already be in a confirmed uptrend) is applied separately, by
    the caller, via the existing, unchanged src.selection.filters.
    trend_filter (see engine.py and the Known Limitations note in the
    M4.6 completion report about why the Compression pathway does NOT
    also require that same trend gate)."""
    sliced = ind.slice_to_as_of(df, as_of)
    lb = v2_config.PULLBACK_SWING_HIGH_LOOKBACK_DAYS
    if len(sliced) < lb:
        return False, None, "Insufficient history for a swing-high read"
    swing_high = float(sliced["high"].tail(lb).max())
    last_close = float(sliced["close"].iloc[-1])
    if swing_high <= 0:
        return False, None, "Invalid swing high"
    retracement_pct = (swing_high - last_close) / swing_high * 100
    eligible = v2_config.PULLBACK_MIN_RETRACEMENT_PCT <= retracement_pct <= v2_config.PULLBACK_MAX_RETRACEMENT_PCT
    detail = f"{retracement_pct:.1f}% off the {lb}-session swing high (Rs.{swing_high:.2f})"
    return eligible, retracement_pct, detail


def evaluate_compression_pathway(df: pd.DataFrame, as_of: date, volume_result,
                                  compression_result: CompressionResult,
                                  dimension_scores: Dict) -> ConfirmationResult:
    """Model 3.9 (Hybrid), compression leg. Volume Expansion is the
    literal entry trigger for this pathway (design blueprint Section
    11.3, Step 5) -- mandatory, not just one vote among several
    supporting confirmations.

    `compression_result` MUST be the caller's already-computed,
    exclude_last=True CompressionResult (the state heading INTO
    today's trigger session, not today's own now-expanding candle) --
    see compute_compression's exclude_last docstring for why. This
    function derives base_formation from it directly rather than
    recomputing compression a second time (which, without
    exclude_last, would contradict itself on the exact trigger day)."""
    confirmations = {}
    confirmations["volume_expansion"] = volume_result.expansion_detected
    confirmations["volume_dryup"] = volume_result.dryup_detected
    bq = dimension_scores.get("breakout_quality")
    confirmations["breakout_quality"] = bool(bq is not None and bq.available and bq.score >= v2_config.BREAKOUT_QUALITY_MIN_SCORE)
    confirmations["base_formation"] = bool(compression_result.available and
                                            compression_result.sessions_compressed >= v2_config.BASE_FORMATION_MIN_COMPRESSED_SESSIONS)
    confirmations["support_retest"] = support_retest(df, as_of)

    supporting = {k: v for k, v in confirmations.items() if k != "volume_expansion"}
    supporting_count = sum(1 for v in supporting.values() if v)
    passed = confirmations["volume_expansion"] and supporting_count >= v2_config.COMPRESSION_PATHWAY_MIN_SUPPORTING_CONFIRMATIONS
    quality = 100.0 * (sum(1 for v in confirmations.values() if v) / len(confirmations))
    reason = f"Compression pathway: {sum(confirmations.values())}/{len(confirmations)} confirmations"
    if not passed:
        reason += (" -- volume_expansion (mandatory trigger) not confirmed" if not confirmations["volume_expansion"]
                    else f" -- only {supporting_count}/{len(supporting)} supporting confirmations, need "
                         f"{v2_config.COMPRESSION_PATHWAY_MIN_SUPPORTING_CONFIRMATIONS}")
    return ConfirmationResult(confirmations=confirmations, confirmation_quality_score=quality,
                               passed=passed, reason=reason)


def evaluate_pullback_pathway(df: pd.DataFrame, as_of: date, dimension_scores: Dict) -> ConfirmationResult:
    """Model 3.9 (Hybrid), pullback leg. Higher Low is the structural
    requirement for this pathway (design blueprint Section 5: "required
    confirmation for Model 3.1 candidates specifically") -- mandatory."""
    confirmations = {}
    confirmations["higher_low"] = higher_low(df, as_of)
    confirmations["higher_high"] = higher_high(df, as_of)
    confirmations["support_retest"] = support_retest(df, as_of)
    bq = dimension_scores.get("breakout_quality")
    confirmations["breakout_quality"] = bool(bq is not None and bq.available and bq.score >= v2_config.BREAKOUT_QUALITY_MIN_SCORE)
    mo = dimension_scores.get("momentum")
    confirmations["momentum_confirmation"] = bool(mo is not None and mo.available and mo.score >= v2_config.MOMENTUM_CONFIRMATION_MIN_SCORE)

    supporting = {k: v for k, v in confirmations.items() if k != "higher_low"}
    supporting_count = sum(1 for v in supporting.values() if v)
    passed = confirmations["higher_low"] and supporting_count >= v2_config.PULLBACK_PATHWAY_MIN_SUPPORTING_CONFIRMATIONS
    quality = 100.0 * (sum(1 for v in confirmations.values() if v) / len(confirmations))
    reason = f"Pullback pathway: {sum(confirmations.values())}/{len(confirmations)} confirmations"
    if not passed:
        reason += (" -- higher_low (mandatory structural requirement) not confirmed" if not confirmations["higher_low"]
                    else f" -- only {supporting_count}/{len(supporting)} supporting confirmations, need "
                         f"{v2_config.PULLBACK_PATHWAY_MIN_SUPPORTING_CONFIRMATIONS}")
    return ConfirmationResult(confirmations=confirmations, confirmation_quality_score=quality,
                               passed=passed, reason=reason)
