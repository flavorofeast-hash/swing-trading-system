"""The Scoring Engine (M3 Stage 10 input): a transparent, weighted
composite score across 10 dimensions. Every dimension is 0-100,
independently computed and explainable via its DimensionScore.detail;
weights live in config.SCORING_WEIGHTS and are renormalized across
whatever dimensions are actually available, exactly like
src.regime.engine.MarketRegimeEngine._composite_score -- a missing
dimension is never silently defaulted to a fabricated neutral value,
it is excluded and the gap is visible in warnings.
"""
from datetime import date
from typing import Dict, Optional, Tuple
import numpy as np
import pandas as pd

from src.regime.models import DimensionScore
from src.selection import config
from src.selection import indicators as ind


def trend_score(df: pd.DataFrame, as_of: date) -> DimensionScore:
    sliced = ind.slice_to_as_of(df, as_of)
    if len(sliced) < config.TREND_EMA_HISTORY_DAYS:
        return DimensionScore("trend", 50.0, None, available=False,
                               detail=f"Insufficient history ({len(sliced)} rows, need {config.TREND_EMA_HISTORY_DAYS})")
    close = sliced["close"]
    ema50, ema200 = ind.compute_ema(close, 50), ind.compute_ema(close, 200)
    adx = ind.compute_adx(sliced, 14)
    last_close, last_ema50, last_ema200, last_adx = close.iloc[-1], ema50.iloc[-1], ema200.iloc[-1], adx.iloc[-1]

    if last_close > last_ema50 > last_ema200:
        alignment = 100.0
    elif last_close > last_ema200:
        alignment = 65.0
    elif last_close > last_ema50:
        alignment = 45.0
    else:
        alignment = 20.0
    strength_adj = float(np.clip((last_adx - 20) / 2, -15, 15))
    score = float(np.clip(alignment + strength_adj, 0, 100))
    return DimensionScore("trend", score, float(last_close),
                           detail=f"close={last_close:.2f} EMA50={last_ema50:.2f} EMA200={last_ema200:.2f} ADX14={last_adx:.1f}")


def momentum_score(df: pd.DataFrame, as_of: date) -> DimensionScore:
    sliced = ind.slice_to_as_of(df, as_of)
    roc21 = ind.compute_roc(sliced["close"], 21)
    if roc21 is None:
        return DimensionScore("momentum", 50.0, None, available=False, detail="Insufficient history for 21-day ROC")
    rsi = ind.compute_rsi(sliced["close"], 14).iloc[-1]
    # RSI centered at 62.5 (middle of the constructive 50-75 band) scores highest;
    # ROC contributes a scaled, clipped adjustment on top.
    rsi_component = 100 - abs(rsi - 62.5) * (100 / 62.5)
    roc_component = float(np.clip(roc21 * 2, -30, 30))
    score = float(np.clip(0.7 * rsi_component + 0.3 * (50 + roc_component), 0, 100))
    return DimensionScore("momentum", score, roc21, detail=f"RSI14={rsi:.1f}, 21-day ROC={roc21:.1f}%")


def volume_score(df: pd.DataFrame, as_of: date) -> DimensionScore:
    sliced = ind.slice_to_as_of(df, as_of)
    if len(sliced) < config.VOLUME_CONFIRMATION_LOOKBACK_DAYS + 1:
        return DimensionScore("volume", 50.0, None, available=False, detail="Insufficient history for a volume-ratio read")
    avg_vol = sliced["volume"].iloc[-(config.VOLUME_CONFIRMATION_LOOKBACK_DAYS + 1):-1].mean()
    last_vol = sliced["volume"].iloc[-1]
    ratio = last_vol / avg_vol if avg_vol > 0 else 0.0
    score = float(np.clip(50 * ratio, 0, 100))
    return DimensionScore("volume", score, ratio, detail=f"Volume ratio {ratio:.2f}x the 20-day average")


def relative_strength_score(df: pd.DataFrame, benchmark_df: pd.DataFrame, as_of: date) -> DimensionScore:
    sliced = ind.slice_to_as_of(df, as_of)
    bench = ind.slice_to_as_of(benchmark_df, as_of)
    rs = ind.blended_relative_strength(sliced, bench, config.RS_WINDOW_WEIGHTS)
    if rs is None:
        return DimensionScore("relative_strength", 50.0, None, available=False, detail="Insufficient history for relative strength")
    # rs is a %-point differential vs the benchmark; +/-15 points maps to the score extremes.
    score = float(np.clip(50 + (rs / 15) * 50, 0, 100))
    return DimensionScore("relative_strength", score, rs, detail=f"Blended RS vs NIFTY 50: {rs:+.1f} pts")


def sector_strength_score(sector_status: Optional[str], sector_rank: Optional[int],
                           sector_total: Optional[int]) -> DimensionScore:
    if sector_status is None or sector_rank is None or not sector_total:
        return DimensionScore("sector_strength", 50.0, None, available=False, detail="No sector ranking available")
    # Rank 1 of N -> 100, rank N of N -> ~0, linear in between.
    score = float(np.clip(100 * (sector_total - sector_rank + 1) / sector_total, 0, 100))
    return DimensionScore("sector_strength", score, float(sector_rank),
                           detail=f"Sector rank {sector_rank}/{sector_total} ({sector_status})")


def breakout_quality_score(df: pd.DataFrame, as_of: date) -> DimensionScore:
    sliced = ind.slice_to_as_of(df, as_of)
    high_252 = ind.rolling_high(sliced, 252)
    close = float(sliced["close"].iloc[-1])
    if high_252 is None or high_252 <= 0:
        return DimensionScore("breakout_quality", 50.0, None, available=False, detail="Insufficient history for a 52-week high")
    dist_pct = max(0.0, (high_252 - close) / high_252 * 100)
    proximity_score = float(np.clip(100 - dist_pct * config.BREAKOUT_DISTANCE_SCALE_FACTOR, 0, 100))
    prior_20d_high = ind.rolling_high(sliced, 20, exclude_last=True)
    fresh_breakout = prior_20d_high is not None and close > prior_20d_high
    score = max(proximity_score, config.BREAKOUT_FRESH_HIGH_SCORE) if fresh_breakout else proximity_score
    detail = f"{dist_pct:.1f}% below 52-week high"
    if fresh_breakout:
        detail += "; fresh breakout above the prior 20-day high"
    return DimensionScore("breakout_quality", score, dist_pct, detail=detail)


def volatility_score(df: pd.DataFrame, as_of: date) -> DimensionScore:
    sliced = ind.slice_to_as_of(df, as_of)
    if len(sliced) < config.ATR_PERIOD + 1:
        return DimensionScore("volatility", 50.0, None, available=False, detail="Insufficient history for ATR")
    atr = ind.compute_atr(sliced, config.ATR_PERIOD).iloc[-1]
    close = sliced["close"].iloc[-1]
    if close <= 0:
        return DimensionScore("volatility", 50.0, None, available=False, detail="Invalid price")
    atr_pct = (atr / close) * 100
    mid = (config.VOLATILITY_ATR_PCT_MIN + config.VOLATILITY_ATR_PCT_MAX) / 2
    half_width = (config.VOLATILITY_ATR_PCT_MAX - config.VOLATILITY_ATR_PCT_MIN) / 2
    score = float(np.clip(100 * (1 - abs(atr_pct - mid) / half_width), 0, 100))
    return DimensionScore("volatility", score, atr_pct, detail=f"ATR% {atr_pct:.1f}% (workable band {config.VOLATILITY_ATR_PCT_MIN}-{config.VOLATILITY_ATR_PCT_MAX}%)")


def liquidity_score(df: pd.DataFrame, as_of: date) -> DimensionScore:
    sliced = ind.slice_to_as_of(df, as_of)
    if len(sliced) < config.LIQUIDITY_LOOKBACK_DAYS:
        return DimensionScore("liquidity", 50.0, None, available=False, detail="Insufficient history for a turnover read")
    recent = sliced.tail(config.LIQUIDITY_LOOKBACK_DAYS)
    turnover = float((recent["close"] * recent["volume"]).mean())
    ratio = turnover / config.MIN_AVG_DAILY_TURNOVER_RS if config.MIN_AVG_DAILY_TURNOVER_RS > 0 else 0.0
    score = float(np.clip(50 + 50 * (np.log(max(ratio, 0.01)) / np.log(config.LIQUIDITY_SCORE_LOG_BASE)), 0, 100))
    return DimensionScore("liquidity", score, turnover, detail=f"Average daily turnover Rs.{turnover:,.0f}")


def risk_reward_score(risk_reward_ratio: Optional[float]) -> DimensionScore:
    if risk_reward_ratio is None:
        return DimensionScore("risk_reward", 50.0, None, available=False, detail="Risk Engine output unavailable")
    span = config.RISK_REWARD_SCORE_CEILING - config.RISK_MIN_REWARD_RATIO
    score = float(np.clip(50 + 50 * (risk_reward_ratio - config.RISK_MIN_REWARD_RATIO) / span, 0, 100)) if span > 0 else 50.0
    return DimensionScore("risk_reward", score, risk_reward_ratio, detail=f"R:R {risk_reward_ratio:.2f}")


def composite_score(scores: Dict[str, DimensionScore]) -> Tuple[float, list]:
    """Same renormalize-on-missing pattern as
    MarketRegimeEngine._composite_score: weight of any unavailable
    dimension is redistributed proportionally across the available
    ones, never silently defaulted."""
    missing = [name for name, s in scores.items() if not s.available]
    available_weight = sum(w for name, w in config.SCORING_WEIGHTS.items()
                            if name in scores and scores[name].available)
    if available_weight <= 0:
        return 50.0, missing
    total = 0.0
    for name, weight in config.SCORING_WEIGHTS.items():
        if name not in scores or not scores[name].available or weight == 0:
            continue
        total += scores[name].score * (weight / available_weight)
    return float(total), missing
