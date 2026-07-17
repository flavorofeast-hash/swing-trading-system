"""Compression Score -- Entry Engine V2's Early Detection Engine
(design blueprint Section 4). Scores potential energy: how tightly a
stock's range/volatility has contracted relative to ITS OWN trailing
history, never against any fixed absolute threshold -- "tight" is
inherently relative to each stock's own normal behavior, which is why
every measure below is expressed as a percentile rank within a
trailing window, not a raw level.

Three independent, cross-validating measures, each a percentile rank
of the latest reading within its own trailing COMPRESSION_LOOKBACK_DAYS
distribution:
  * ATR percentile           (true-range-based volatility)
  * Bollinger Bandwidth percentile (band-width-based volatility)
  * Range tightness percentile     (close-to-close stdev, a price-action-level,
                                     intraday-range-independent cross-check)

A stock is "compressed" when at least COMPRESSION_MIN_MEASURES_AGREEING
of the three are at/below COMPRESSION_PERCENTILE_MAX, AND that
agreement has held for at least COMPRESSION_MIN_SESSIONS consecutive
sessions -- a single quiet day is noise, not a genuine compression
regime (design blueprint Section 4.1).

`exclude_last`: the session a coiled setup's compression actually
RESOLVES on is, by construction, a wide/high-volume session -- if that
same session's own candle were included in the compression read, it
would immediately (and trivially) un-classify the setup as
"compressed" on the exact day the rest of the Confirmation Engine
(Volume Expansion) wants to treat it as the trigger. src.entry_v2.
engine.py therefore calls this with exclude_last=True when deciding
Compression pathway eligibility and when scoring the compression
dimension -- describing "how coiled was this setup heading into
today's trigger session", not "is today, the breakout day itself,
still quiet". This mirrors the exact same exclude_last convention
src.selection.scoring.breakout_quality_score and src.selection.risk
already use (rolling_high(..., exclude_last=True)) for the identical
reason: a fresh breakout day's own high should not trivially satisfy
"above the prior high".

This module never looks beyond `as_of`: every series is built from
src.selection.indicators.slice_to_as_of(df, as_of), the same
look-ahead-safe slicing V1 relies on everywhere.
"""
from dataclasses import dataclass
from datetime import date
from typing import Optional
import numpy as np
import pandas as pd

from src.entry_v2 import config as v2_config
from src.selection import indicators as ind


@dataclass
class CompressionResult:
    is_compressed: bool
    score: float                              # 0-100, higher = more compressed (more potential energy)
    atr_percentile: Optional[float]
    bandwidth_percentile: Optional[float]
    range_tightness_percentile: Optional[float]
    sessions_compressed: int
    available: bool = True
    detail: str = ""


def _atr_pct_series(sliced: pd.DataFrame) -> pd.Series:
    return ind.compute_atr(sliced, v2_config.COMPRESSION_ATR_PERIOD) / sliced["close"]


def _bandwidth_series(sliced: pd.DataFrame) -> pd.Series:
    close = sliced["close"]
    basis = close.rolling(v2_config.COMPRESSION_BANDWIDTH_PERIOD).mean()
    stdev = close.rolling(v2_config.COMPRESSION_BANDWIDTH_PERIOD).std()
    return (2 * v2_config.COMPRESSION_BANDWIDTH_STDDEV * stdev) / basis


def _range_tightness_series(sliced: pd.DataFrame) -> pd.Series:
    close = sliced["close"]
    return close.rolling(v2_config.COMPRESSION_RANGE_TIGHTNESS_WINDOW).std() / close


def _rolling_percentile(series: pd.Series, window: int) -> pd.Series:
    """For each point, its own percentile rank (0-100) within the
    preceding `window` readings (inclusive of itself) -- a low value
    means "one of the tightest readings in the window", not "an
    absolute low level"."""
    def _pct(w):
        return float((w <= w[-1]).sum()) / len(w) * 100
    return series.rolling(window).apply(_pct, raw=True)


def compute_compression(df: pd.DataFrame, as_of: date, exclude_last: bool = False) -> CompressionResult:
    sliced = ind.slice_to_as_of(df, as_of)
    if exclude_last:
        sliced = sliced.iloc[:-1]
    warmup = max(v2_config.COMPRESSION_ATR_PERIOD, v2_config.COMPRESSION_BANDWIDTH_PERIOD,
                 v2_config.COMPRESSION_RANGE_TIGHTNESS_WINDOW)
    min_len = v2_config.COMPRESSION_LOOKBACK_DAYS + warmup
    if len(sliced) < min_len:
        return CompressionResult(is_compressed=False, score=50.0, atr_percentile=None,
                                  bandwidth_percentile=None, range_tightness_percentile=None,
                                  sessions_compressed=0, available=False,
                                  detail=f"Insufficient history ({len(sliced)} rows, need {min_len})")

    atr_s = _atr_pct_series(sliced)
    bw_s = _bandwidth_series(sliced)
    rt_s = _range_tightness_series(sliced)

    window = v2_config.COMPRESSION_LOOKBACK_DAYS
    atr_p = _rolling_percentile(atr_s, window)
    bw_p = _rolling_percentile(bw_s, window)
    rt_p = _rolling_percentile(rt_s, window)

    combined = pd.concat([atr_p, bw_p, rt_p], axis=1)
    combined.columns = ["atr", "bw", "rt"]
    combined = combined.dropna()
    if combined.empty:
        return CompressionResult(is_compressed=False, score=50.0, atr_percentile=None,
                                  bandwidth_percentile=None, range_tightness_percentile=None,
                                  sessions_compressed=0, available=False,
                                  detail="Insufficient history for a compression read")

    agreeing = (combined <= v2_config.COMPRESSION_PERCENTILE_MAX).sum(axis=1)

    sessions_compressed = 0
    for val in agreeing.iloc[::-1]:
        if val >= v2_config.COMPRESSION_MIN_MEASURES_AGREEING:
            sessions_compressed += 1
        else:
            break

    is_compressed = sessions_compressed >= v2_config.COMPRESSION_MIN_SESSIONS

    atr_pctile, bw_pctile, rt_pctile = (float(combined["atr"].iloc[-1]), float(combined["bw"].iloc[-1]),
                                          float(combined["rt"].iloc[-1]))
    mean_pctile = (atr_pctile + bw_pctile + rt_pctile) / 3
    score = float(np.clip(100 - mean_pctile, 0, 100))

    detail = (f"ATR%ile={atr_pctile:.0f} BW%ile={bw_pctile:.0f} RangeTightness%ile={rt_pctile:.0f}, "
              f"{sessions_compressed} consecutive session(s) compressed "
              f"({'compressed' if is_compressed else 'not compressed'}"
              f"{', excluding the trigger session itself' if exclude_last else ''})")
    return CompressionResult(is_compressed=is_compressed, score=score, atr_percentile=atr_pctile,
                              bandwidth_percentile=bw_pctile, range_tightness_percentile=rt_pctile,
                              sessions_compressed=sessions_compressed, available=True, detail=detail)
