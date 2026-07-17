"""Relative Strength Acceleration -- Entry Engine V2's redesign of the
relative-strength dimension (design blueprint Section 6). Replaces
V1's LEVEL-based relative_strength_score (rewards stocks that have
ALREADY outperformed -- shown in M4.5 to correlate BACKWARDS with
outcome: corr with win -0.23, corr with net P&L -0.30) with a RANK
DERIVATIVE: the change in a stock's relative-strength percentile rank,
against the rest of the traded universe, over a rolling window. A
stock accelerating from a lower rank toward leadership scores higher
than a stock that has been sitting at the top of the rank for a while,
even if the second stock's absolute RS level is higher -- this
directly targets "stocks about to lead" rather than "stocks that
already lead" (design blueprint Section 1's philosophical inversion).

Cross-sectional (whole-universe) ranking is computed once per as_of
date by the caller (rank_universe_by_relative_strength) and reused
across every candidate that day, rather than recomputed per symbol --
a performance consideration only; the result is identical either way.

Reuses src.selection.indicators.blended_relative_strength (same
underlying relative-return calculation V1 already uses) and
src.selection.config.RS_WINDOW_WEIGHTS -- only the SCORING formula
built on top of that raw number changes, not the underlying data
pipeline, per Section 6's "Advantages" of this redesign.
"""
from dataclasses import dataclass
from datetime import date
from typing import Dict, Optional
import numpy as np
import pandas as pd

from src.entry_v2 import config as v2_config
from src.selection import config as sel_config
from src.selection import indicators as ind


@dataclass
class RSAccelerationResult:
    current_rank_pct: Optional[float]     # 0-100, this stock's percentile rank in the universe today
    past_rank_pct: Optional[float]        # 0-100, its percentile rank RS_RANK_DERIVATIVE_LOOKBACK_DAYS sessions ago
    rank_derivative: Optional[float]      # current - past; positive = accelerating up the ranks
    score: float
    available: bool = True
    detail: str = ""


def _rs_value(df: pd.DataFrame, benchmark_df: pd.DataFrame, as_of: date, sessions_back: int = 0) -> Optional[float]:
    """Same blended relative-strength value V1 computes, optionally
    evaluated as of `sessions_back` sessions before `as_of` by slicing
    both series that many rows shorter -- purely positional, still only
    ever uses each series' own causal history up to that earlier point,
    so this stays look-ahead-safe."""
    sliced = ind.slice_to_as_of(df, as_of)
    bench = ind.slice_to_as_of(benchmark_df, as_of)
    if sessions_back > 0:
        if len(sliced) <= sessions_back or len(bench) <= sessions_back:
            return None
        sliced = sliced.iloc[:-sessions_back]
        bench = bench.iloc[:-sessions_back]
    return ind.blended_relative_strength(sliced, bench, sel_config.RS_WINDOW_WEIGHTS)


def rank_universe_by_relative_strength(stock_data: Dict[str, pd.DataFrame], benchmark_df: pd.DataFrame,
                                        as_of: date, sessions_back: int = 0) -> Dict[str, float]:
    """0-100 percentile rank of every symbol with a computable RS value
    as of `as_of` (or `sessions_back` sessions before it) -- lowest RS
    maps to 0, highest RS to 100. Symbols without enough history are
    simply absent from the result, exactly like every other
    "insufficient history" case in this codebase -- never defaulted to
    a fabricated rank."""
    values = {}
    for symbol, df in stock_data.items():
        rs = _rs_value(df, benchmark_df, as_of, sessions_back)
        if rs is not None:
            values[symbol] = rs
    if not values:
        return {}
    ordered = sorted(values, key=lambda s: values[s])
    n = len(ordered)
    return {s: (i / (n - 1) * 100 if n > 1 else 50.0) for i, s in enumerate(ordered)}


def compute_rs_acceleration(symbol: str, current_ranks: Dict[str, float],
                             past_ranks: Dict[str, float]) -> RSAccelerationResult:
    current = current_ranks.get(symbol)
    past = past_ranks.get(symbol)
    if current is None or past is None:
        return RSAccelerationResult(current_rank_pct=current, past_rank_pct=past, rank_derivative=None,
                                     score=50.0, available=False,
                                     detail="Insufficient history for a relative-strength rank read")
    derivative = current - past
    score = float(np.clip(50 + derivative * v2_config.RS_ACCELERATION_SCALE, 0, 100))
    detail = (f"Relative-strength rank {past:.0f}%ile -> {current:.0f}%ile "
              f"({'+' if derivative >= 0 else ''}{derivative:.1f} pts over "
              f"{v2_config.RS_RANK_DERIVATIVE_LOOKBACK_DAYS} sessions)")
    return RSAccelerationResult(current_rank_pct=current, past_rank_pct=past, rank_derivative=derivative,
                                 score=score, available=True, detail=detail)
