"""The 10-stage filter pipeline (M3 mandate). Each stage is a pure
function returning (passed: bool, reason: str, detail: str) -- a
stock that fails any stage is rejected with that stage's reason and
never reaches a later stage, exactly as specified: "Only stocks
surviving every stage should proceed."

Stage numbering matches the M3 mission spec:
  1. Market Regime Approval    5. Momentum Filter        9. Risk Assessment
  2. Sector Approval           6. Volume Confirmation   10. Ranking Engine (scoring.py)
  3. Liquidity Filter          7. Relative Strength Filter
  4. Trend Filter              8. Volatility Filter

Stages 1-2 operate on the shared regime/sector context, not
per-stock data, so they're evaluated once and applied to every
candidate; stages 3-9 are per-stock.
"""
from datetime import date
from typing import Optional, Tuple
import pandas as pd

from src.selection import config
from src.selection import indicators as ind


def regime_approval(regime_allow_new_buys: bool, regime_capital_preservation: bool,
                     regime_name: str) -> Tuple[bool, str, str]:
    """Stage 1. The Regime Engine is the master controller -- if it says
    no new buys, or capital preservation is active, nothing proceeds,
    regardless of how good any individual stock looks."""
    if regime_capital_preservation:
        return False, "Market Regime Restriction", f"Capital preservation is active under {regime_name}"
    if not regime_allow_new_buys:
        return False, "Market Regime Restriction", f"{regime_name} does not allow new buys"
    return True, "", f"{regime_name} permits new buys"


def sector_approval(sector_status: Optional[str], sector_ranking_available: bool) -> Tuple[bool, str, str]:
    """Stage 2. Requires the stock's sector to carry one of
    config.ALLOWED_SECTOR_STATUSES per the Sector Engine's ranking. If
    the Sector Engine has no ranking available at all (too few sectors
    with data), this stage is skipped rather than blocking every stock
    on a data gap -- consistent with the Sector Engine's own
    "withhold, don't fabricate" rule (M2)."""
    if not sector_ranking_available:
        return True, "", "Sector ranking unavailable -- stage skipped, not treated as a failure"
    if sector_status is None:
        return False, "Sector Weakness", "Stock's sector is not present in the current sector ranking"
    if sector_status not in config.ALLOWED_SECTOR_STATUSES:
        return False, "Sector Weakness", f"Sector status is {sector_status}, requires one of {config.ALLOWED_SECTOR_STATUSES}"
    return True, "", f"Sector status is {sector_status}"


def liquidity_filter(df: pd.DataFrame, as_of: date) -> Tuple[bool, str, str]:
    """Stage 3."""
    sliced = ind.slice_to_as_of(df, as_of)
    if len(sliced) < config.LIQUIDITY_LOOKBACK_DAYS:
        return False, "Low Volume", f"Only {len(sliced)} rows, need {config.LIQUIDITY_LOOKBACK_DAYS} for a turnover read"
    last_close = float(sliced["close"].iloc[-1])
    if last_close < config.MIN_PRICE_RS:
        return False, "Low Volume", f"Price Rs.{last_close:.2f} below the Rs.{config.MIN_PRICE_RS} minimum"
    recent = sliced.tail(config.LIQUIDITY_LOOKBACK_DAYS)
    turnover = float((recent["close"] * recent["volume"]).mean())
    if turnover < config.MIN_AVG_DAILY_TURNOVER_RS:
        return False, "Low Volume", f"Average daily turnover Rs.{turnover:,.0f} below the Rs.{config.MIN_AVG_DAILY_TURNOVER_RS:,.0f} floor"
    return True, "", f"Average daily turnover Rs.{turnover:,.0f}"


def trend_filter(df: pd.DataFrame, as_of: date) -> Tuple[bool, str, str]:
    """Stage 4. Requires an established, strong uptrend: price above a
    rising EMA50 above EMA200, with ADX confirming real trend strength
    (not just direction)."""
    sliced = ind.slice_to_as_of(df, as_of)
    if len(sliced) < config.TREND_EMA_HISTORY_DAYS:
        return False, "Weak Trend", f"Only {len(sliced)} rows, need {config.TREND_EMA_HISTORY_DAYS} for EMA200"
    close = sliced["close"]
    ema50, ema200 = ind.compute_ema(close, 50), ind.compute_ema(close, 200)
    adx = ind.compute_adx(sliced, 14)
    last_close, last_ema50, last_ema200, last_adx = close.iloc[-1], ema50.iloc[-1], ema200.iloc[-1], adx.iloc[-1]

    if not (last_close > last_ema50 > last_ema200):
        return False, "Weak Trend", (f"close={last_close:.2f} EMA50={last_ema50:.2f} EMA200={last_ema200:.2f} "
                                      f"-- not in aligned uptrend order")
    if last_adx < config.TREND_MIN_ADX:
        return False, "Weak Trend", f"ADX14={last_adx:.1f} below the {config.TREND_MIN_ADX} minimum"
    return True, "", f"close > EMA50 > EMA200, ADX14={last_adx:.1f}"


def momentum_filter(df: pd.DataFrame, as_of: date) -> Tuple[bool, str, str]:
    """Stage 5. RSI in the constructive middle band (not overbought,
    not weak) and genuine positive rate of change over 21 sessions."""
    sliced = ind.slice_to_as_of(df, as_of)
    roc21 = ind.compute_roc(sliced["close"], 21)
    if roc21 is None:
        return False, "Weak Trend", "Insufficient history for a 21-day rate of change"
    rsi = ind.compute_rsi(sliced["close"], 14).iloc[-1]
    if not (config.MOMENTUM_RSI_FLOOR <= rsi <= config.MOMENTUM_RSI_CEILING):
        return False, "Weak Relative Strength", f"RSI14={rsi:.1f} outside the {config.MOMENTUM_RSI_FLOOR}-{config.MOMENTUM_RSI_CEILING} band"
    if roc21 < config.MOMENTUM_MIN_ROC_21D_PCT:
        return False, "Weak Relative Strength", f"21-day ROC {roc21:.1f}% below the {config.MOMENTUM_MIN_ROC_21D_PCT}% minimum"
    return True, "", f"RSI14={rsi:.1f}, 21-day ROC={roc21:.1f}%"


def volume_confirmation_filter(df: pd.DataFrame, as_of: date) -> Tuple[bool, str, str]:
    """Stage 6. Today's volume must confirm the move -- meaningfully
    above the recent average, not a low-conviction drift."""
    sliced = ind.slice_to_as_of(df, as_of)
    if len(sliced) < config.VOLUME_CONFIRMATION_LOOKBACK_DAYS + 1:
        return False, "Low Volume", "Insufficient history for a volume-ratio read"
    avg_vol = sliced["volume"].iloc[-(config.VOLUME_CONFIRMATION_LOOKBACK_DAYS + 1):-1].mean()
    last_vol = sliced["volume"].iloc[-1]
    ratio = last_vol / avg_vol if avg_vol > 0 else 0.0
    if ratio < config.VOLUME_CONFIRMATION_MIN_RATIO:
        return False, "Low Volume", f"Volume ratio {ratio:.2f}x below the {config.VOLUME_CONFIRMATION_MIN_RATIO}x minimum"
    return True, "", f"Volume ratio {ratio:.2f}x the {config.VOLUME_CONFIRMATION_LOOKBACK_DAYS}-day average"


def relative_strength_filter(df: pd.DataFrame, benchmark_df: pd.DataFrame, as_of: date) -> Tuple[bool, str, str]:
    """Stage 7. Must be genuinely outperforming the NIFTY 50 benchmark
    over the blended window, not merely rising in isolation."""
    sliced = ind.slice_to_as_of(df, as_of)
    bench = ind.slice_to_as_of(benchmark_df, as_of)
    rs = ind.blended_relative_strength(sliced, bench, config.RS_WINDOW_WEIGHTS)
    if rs is None:
        return False, "Weak Relative Strength", "Insufficient history for a relative-strength read"
    if rs < config.RS_MIN_BLENDED_SCORE:
        return False, "Weak Relative Strength", f"Blended RS {rs:.1f} below the benchmark (minimum {config.RS_MIN_BLENDED_SCORE})"
    return True, "", f"Blended RS vs NIFTY 50: +{rs:.1f}"


def volatility_filter(df: pd.DataFrame, as_of: date) -> Tuple[bool, str, str]:
    """Stage 8. ATR% of price must sit in a workable band -- neither so
    tame that a sane stop barely differs from noise, nor so wild that
    the position size needed to keep risk constant becomes impractical."""
    sliced = ind.slice_to_as_of(df, as_of)
    if len(sliced) < config.ATR_PERIOD + 1:
        return False, "High Volatility", "Insufficient history for an ATR read"
    atr = ind.compute_atr(sliced, config.ATR_PERIOD).iloc[-1]
    close = sliced["close"].iloc[-1]
    atr_pct = (atr / close) * 100 if close > 0 else None
    if atr_pct is None:
        return False, "High Volatility", "Could not compute ATR%"
    if atr_pct < config.VOLATILITY_ATR_PCT_MIN:
        return False, "High Volatility", f"ATR% {atr_pct:.1f}% below the {config.VOLATILITY_ATR_PCT_MIN}% floor (too tame to trade)"
    if atr_pct > config.VOLATILITY_ATR_PCT_MAX:
        return False, "High Volatility", f"ATR% {atr_pct:.1f}% above the {config.VOLATILITY_ATR_PCT_MAX}% ceiling (unmanageable risk)"
    return True, "", f"ATR% {atr_pct:.1f}% within the {config.VOLATILITY_ATR_PCT_MIN}-{config.VOLATILITY_ATR_PCT_MAX}% band"


def risk_assessment_filter(risk_reward_ratio: float, risk_pct: float) -> Tuple[bool, str, str]:
    """Stage 9. Takes the Risk Engine's independently-computed R:R and
    risk% (never computed here) and applies the minimum acceptable
    bar."""
    if risk_pct > config.RISK_MAX_RISK_PCT_OF_ENTRY:
        return False, "Poor Risk Reward", f"Risk {risk_pct:.1f}% of entry exceeds the {config.RISK_MAX_RISK_PCT_OF_ENTRY}% ceiling"
    if risk_reward_ratio < config.RISK_MIN_REWARD_RATIO:
        return False, "Poor Risk Reward", f"R:R {risk_reward_ratio:.2f} below the {config.RISK_MIN_REWARD_RATIO} minimum"
    return True, "", f"R:R {risk_reward_ratio:.2f}, risk {risk_pct:.1f}% of entry"
