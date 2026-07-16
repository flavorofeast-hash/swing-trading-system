"""Individual market-dimension scorers for the Regime Engine.

Every function here is a pure function: given a DataFrame already
sliced to date <= as_of (the caller's job -- see data_feed.py), it
returns a DimensionScore. Nothing in this module queries the database
or knows about "today" vs "the future" -- that separation is exactly
what makes look-ahead bias structurally hard to introduce here: a
caller would have to deliberately hand in future rows.

Note on duplicated EMA/ADX math: src/screeners/technical_indicators.py
already computes EMA/ADX for individual stocks. The small helpers below
duplicate that formula rather than importing it, so that
src/regime/ has zero dependency on src/screeners/ (M2 rule: no
circular dependencies -- src/screeners/ will depend on src/regime/ in
M3, so the reverse dependency must not exist). This is a deliberate,
documented trade-off; consolidating both into a shared src/indicators/
package is flagged as a known limitation / future improvement rather
than done here, to avoid restructuring M3-scope files during M2.
"""
from datetime import date, timedelta
from typing import Optional
import numpy as np
import pandas as pd

from src.regime.models import DimensionScore
from src.regime import config


def slice_to_as_of(df: pd.DataFrame, as_of: date, date_col: str = "date") -> pd.DataFrame:
    if df is None or df.empty:
        return pd.DataFrame()
    return df[df[date_col] <= as_of].sort_values(date_col).reset_index(drop=True)


def compute_ema(series: pd.Series, span: int) -> pd.Series:
    return series.ewm(span=span, adjust=False).mean()


def compute_adx(df: pd.DataFrame, period: int = 14) -> pd.Series:
    high, low, close = df["high"], df["low"], df["close"]
    tr = pd.concat([high - low, (high - close.shift(1)).abs(), (low - close.shift(1)).abs()], axis=1).max(axis=1)
    up_move, down_move = high.diff(), -low.diff()
    plus_dm = up_move.where((up_move > down_move) & (up_move > 0), 0.0)
    minus_dm = down_move.where((down_move > up_move) & (down_move > 0), 0.0)
    atr = tr.ewm(alpha=1 / period, adjust=False).mean()
    plus_di = 100 * (plus_dm.ewm(alpha=1 / period, adjust=False).mean() / atr)
    minus_di = 100 * (minus_dm.ewm(alpha=1 / period, adjust=False).mean() / atr)
    dx = 100 * (plus_di - minus_di).abs() / (plus_di + minus_di)
    return dx.replace([np.inf, -np.inf], 0).fillna(0).ewm(alpha=1 / period, adjust=False).mean()


def _interp_score(value: float, points) -> float:
    """Piecewise-linear interpolation through (x, score) points, sorted
    by x ascending. Clamps to the first/last score outside the range."""
    xs = [p[0] for p in points]
    ys = [p[1] for p in points]
    if value <= xs[0]:
        return float(ys[0])
    if value >= xs[-1]:
        return float(ys[-1])
    return float(np.interp(value, xs, ys))


def trend_score(index_df: pd.DataFrame, as_of: date, label: str, min_history: int = 210) -> DimensionScore:
    df = slice_to_as_of(index_df, as_of)
    if len(df) < min_history:
        return DimensionScore(label, 50.0, None, available=False,
                               detail=f"Insufficient history for {label} ({len(df)} rows, need {min_history})")
    close = df["close"]
    ema50, ema200 = compute_ema(close, 50), compute_ema(close, 200)
    adx = compute_adx(df, 14)
    last_close, last_ema50, last_ema200 = close.iloc[-1], ema50.iloc[-1], ema200.iloc[-1]
    last_adx = adx.iloc[-1]
    ema200_slope = ema200.iloc[-1] - ema200.iloc[-11]  # 10-session slope

    alignment_score = 0.0
    if last_close > last_ema50 > last_ema200:
        alignment_score = 100.0
    elif last_close > last_ema50 and last_ema50 <= last_ema200:
        alignment_score = 70.0
    elif last_close > last_ema200:
        alignment_score = 55.0
    elif last_close < last_ema50 < last_ema200:
        alignment_score = 0.0
    elif last_close < last_ema50:
        alignment_score = 30.0
    else:
        alignment_score = 45.0

    slope_adj = 10 if ema200_slope > 0 else (-10 if ema200_slope < 0 else 0)
    strength_adj = min(10, max(-10, (last_adx - 20) / 2)) if last_close > last_ema200 else -min(10, max(-10, (last_adx - 20) / 2))

    score = float(np.clip(alignment_score + slope_adj + strength_adj, 0, 100))
    detail = (f"{label} close={last_close:.1f} EMA50={last_ema50:.1f} EMA200={last_ema200:.1f} "
              f"(slope {'up' if ema200_slope > 0 else 'down'}), ADX14={last_adx:.1f}")
    return DimensionScore(label, score, float(last_close), detail=detail)


def vix_score(vix_df: pd.DataFrame, as_of: date) -> DimensionScore:
    df = slice_to_as_of(vix_df, as_of)
    if df.empty:
        return DimensionScore("vix", 50.0, None, available=False, detail="No VIX data available")
    level = float(df["close"].iloc[-1])
    score = _interp_score(level, config.VIX_SCORE_POINTS)
    return DimensionScore("vix", score, level, detail=f"India VIX={level:.2f}")


def breadth_score(breadth_df: pd.DataFrame, as_of: date) -> DimensionScore:
    """breadth_df columns: date, pct_above_50dma, pct_above_200dma."""
    df = slice_to_as_of(breadth_df, as_of)
    if df.empty:
        return DimensionScore("breadth", 50.0, None, available=False, detail="No breadth data available")
    row = df.iloc[-1]
    pct_50, pct_200 = float(row["pct_above_50dma"]), float(row["pct_above_200dma"])
    score = (pct_50 + pct_200) / 2
    return DimensionScore("breadth", score, score,
                           detail=f"{pct_50:.0f}% above 50DMA, {pct_200:.0f}% above 200DMA")


def advance_decline_score(ad_df: pd.DataFrame, as_of: date) -> DimensionScore:
    """ad_df columns: date, advances, declines."""
    df = slice_to_as_of(ad_df, as_of)
    if df.empty:
        return DimensionScore("advance_decline", 50.0, None, available=False, detail="No advance/decline data available")
    row = df.iloc[-1]
    adv, dec = float(row["advances"]), float(row["declines"])
    ratio = adv / dec if dec > 0 else (float("inf") if adv > 0 else 1.0)
    # log-scaled around 1.0 = neutral = score 50; ratio 3+ -> ~100, ratio 1/3 -> ~0
    bounded_ratio = min(ratio, 10.0)
    score = float(np.clip(50 + 50 * (np.log(max(bounded_ratio, 0.01)) / np.log(3)), 0, 100))
    return DimensionScore("advance_decline", score, ratio, detail=f"A/D ratio={ratio:.2f} ({adv:.0f} adv / {dec:.0f} dec)")


def new_high_low_score(nhnl_df: pd.DataFrame, as_of: date) -> DimensionScore:
    """nhnl_df columns: date, new_highs, new_lows (counts of stocks
    making a fresh 52-week high/low that day, across the universe)."""
    df = slice_to_as_of(nhnl_df, as_of)
    if df.empty:
        return DimensionScore("new_high_low", 50.0, None, available=False, detail="No new-high/new-low data available")
    row = df.iloc[-1]
    nh, nl = float(row["new_highs"]), float(row["new_lows"])
    total = nh + nl
    ratio = (nh - nl) / total if total > 0 else 0.0
    score = float(np.clip(50 + 50 * ratio, 0, 100))
    return DimensionScore("new_high_low", score, ratio, detail=f"{nh:.0f} new highs vs {nl:.0f} new lows")


def volume_breadth_score(vb_df: pd.DataFrame, as_of: date) -> DimensionScore:
    """vb_df columns: date, advancing_volume, declining_volume."""
    df = slice_to_as_of(vb_df, as_of)
    if df.empty:
        return DimensionScore("volume_breadth", 50.0, None, available=False, detail="No volume breadth data available")
    row = df.iloc[-1]
    av, dv = float(row["advancing_volume"]), float(row["declining_volume"])
    total = av + dv
    ratio = av / total if total > 0 else 0.5
    score = float(np.clip(ratio * 100, 0, 100))
    return DimensionScore("volume_breadth", score, ratio, detail=f"{ratio:.0%} of volume in advancing stocks")


def momentum_score(index_df: pd.DataFrame, as_of: date) -> DimensionScore:
    df = slice_to_as_of(index_df, as_of)
    if len(df) < 64:
        return DimensionScore("momentum", 50.0, None, available=False,
                               detail=f"Insufficient history for momentum ({len(df)} rows, need 64)")
    close = df["close"]
    roc21 = (close.iloc[-1] / close.iloc[-22] - 1) * 100
    roc63 = (close.iloc[-1] / close.iloc[-64] - 1) * 100
    blended = 0.6 * roc21 + 0.4 * roc63
    # +/-10% blended ROC maps to the score extremes; beyond that, clamp.
    score = float(np.clip(50 + (blended / 10) * 50, 0, 100))
    return DimensionScore("momentum", score, blended, detail=f"21d ROC={roc21:.1f}%, 63d ROC={roc63:.1f}%")


def distribution_day_count(index_df: pd.DataFrame, as_of: date,
                            window: int = config.DISTRIBUTION_DAY_WINDOW) -> int:
    df = slice_to_as_of(index_df, as_of)
    if len(df) < window + 1:
        return 0
    recent = df.tail(window + 1).copy()
    recent["pct_change"] = recent["close"].pct_change() * 100
    recent["vol_higher"] = recent["volume"] > recent["volume"].shift(1)
    days = recent.iloc[1:]
    return int(((days["pct_change"] <= config.DISTRIBUTION_DAY_MIN_DECLINE_PCT) & days["vol_higher"]).sum())


def single_day_change_pct(index_df: pd.DataFrame, as_of: date) -> Optional[float]:
    df = slice_to_as_of(index_df, as_of)
    if len(df) < 2:
        return None
    return float((df["close"].iloc[-1] / df["close"].iloc[-2] - 1) * 100)
