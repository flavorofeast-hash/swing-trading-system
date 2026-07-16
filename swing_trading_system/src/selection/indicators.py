"""Pure, look-ahead-safe indicator helpers shared by filters.py,
scoring.py, and risk.py.

Reuses compute_ema / compute_adx / slice_to_as_of from
src.regime.indicators rather than re-duplicating that math a third
time -- selection depending on regime is the intended direction (the
Stock Selection Engine must obey the Regime Engine), so this is not
the circular-dependency situation regime.indicators' own docstring
warns about (that one was specifically about regime never depending on
screeners).
"""
from datetime import date
from typing import Optional
import numpy as np
import pandas as pd

from src.regime.indicators import slice_to_as_of, compute_ema, compute_adx  # noqa: F401 (re-exported)

__all__ = [
    "slice_to_as_of", "compute_ema", "compute_adx",
    "compute_rsi", "compute_atr", "compute_roc",
    "rolling_high", "rolling_low", "blended_relative_strength",
]


def compute_rsi(close: pd.Series, period: int = 14) -> pd.Series:
    delta = close.diff()
    gain = delta.clip(lower=0)
    loss = -delta.clip(upper=0)
    avg_gain = gain.ewm(alpha=1 / period, adjust=False).mean()
    avg_loss = loss.ewm(alpha=1 / period, adjust=False).mean()
    rs = avg_gain / avg_loss.replace(0, np.nan)
    rsi = 100 - (100 / (1 + rs))
    return rsi.fillna(50.0)


def compute_atr(df: pd.DataFrame, period: int = 14) -> pd.Series:
    high, low, close = df["high"], df["low"], df["close"]
    tr = pd.concat([high - low, (high - close.shift(1)).abs(), (low - close.shift(1)).abs()], axis=1).max(axis=1)
    return tr.ewm(alpha=1 / period, adjust=False).mean()


def compute_roc(close: pd.Series, period: int) -> Optional[float]:
    if len(close) <= period:
        return None
    return float((close.iloc[-1] / close.iloc[-(period + 1)] - 1) * 100)


def rolling_high(df: pd.DataFrame, window: int, exclude_last: bool = False) -> Optional[float]:
    series = df["high"].iloc[:-1] if exclude_last else df["high"]
    if len(series) < window:
        return None
    return float(series.tail(window).max())


def rolling_low(df: pd.DataFrame, window: int, exclude_last: bool = False) -> Optional[float]:
    series = df["low"].iloc[:-1] if exclude_last else df["low"]
    if len(series) < window:
        return None
    return float(series.tail(window).min())


def blended_relative_strength(stock_df: pd.DataFrame, benchmark_df: pd.DataFrame,
                               window_weights: dict) -> Optional[float]:
    """Same construction as src.regime.sector_engine._blended_rs, applied
    at the individual-stock level: for each window, (stock's % change -
    benchmark's % change), weighted and summed. Positive means the stock
    outperformed the benchmark over that blend of windows."""
    max_window = max(window_weights)
    if len(stock_df) < max_window + 1 or len(benchmark_df) < max_window + 1:
        return None
    total = 0.0
    for window, weight in window_weights.items():
        stock_roc = (stock_df["close"].iloc[-1] / stock_df["close"].iloc[-(window + 1)] - 1) * 100
        bench_roc = (benchmark_df["close"].iloc[-1] / benchmark_df["close"].iloc[-(window + 1)] - 1) * 100
        total += weight * (stock_roc - bench_roc)
    return float(total)
