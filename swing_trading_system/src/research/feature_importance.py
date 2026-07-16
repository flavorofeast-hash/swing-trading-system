"""M4.5 feature importance estimation: ranks each of M3's 9 scoring
dimensions (src/selection/scoring.py) by how much it actually
correlates with trade outcome in the real 56-trade sample -- not by
theoretical design intent. A dimension whose entry-time score barely
differs between winners and losers, and barely correlates with net
P&L, is contributing complexity without measurable benefit in this
sample; that is reported plainly as a candidate for removal or
redesign, per M4.5's "prefer simplifying the strategy" instruction.

This module performs no fitting, tuning, or filter changes -- it only
measures association between numbers M3 already computed and outcomes
M4 already realized.
"""
import math
from dataclasses import dataclass
from typing import List

from src.backtest.models import Trade

DIMENSIONS = ["trend", "momentum", "volume", "relative_strength", "sector_strength",
              "breakout_quality", "volatility", "liquidity", "risk_reward"]


@dataclass
class FeatureImportanceResult:
    dimension: str
    trade_count: int
    mean_score_winners: float
    mean_score_losers: float
    mean_score_diff: float           # winners - losers; positive means higher scores tend to win
    corr_with_win: float             # point-biserial-style Pearson correlation vs. is_win (0/1)
    corr_with_net_pnl: float         # Pearson correlation vs. net_pnl
    rank_score: float                # |corr_with_win| + |corr_with_net_pnl| -- used only to order the ranking
    verdict: str


def _pearson(xs: List[float], ys: List[float]) -> float:
    n = len(xs)
    if n < 2:
        return 0.0
    mean_x, mean_y = sum(xs) / n, sum(ys) / n
    cov = sum((x - mean_x) * (y - mean_y) for x, y in zip(xs, ys))
    var_x = sum((x - mean_x) ** 2 for x in xs)
    var_y = sum((y - mean_y) ** 2 for y in ys)
    if var_x <= 0 or var_y <= 0:
        return 0.0
    return cov / math.sqrt(var_x * var_y)


def _verdict(rank_score: float) -> str:
    if rank_score < 0.15:
        return "LOW/NO measurable predictive value in this sample"
    if rank_score < 0.30:
        return "WEAK measurable predictive value"
    return "MEANINGFUL predictive value in this sample"


def compute_feature_importance(trades: List[Trade]) -> List[FeatureImportanceResult]:
    results = []
    for dim in DIMENSIONS:
        valid = [(t.dimension_scores_at_entry.get(dim), t) for t in trades if dim in t.dimension_scores_at_entry]
        if not valid:
            continue
        winners = [s for s, t in valid if t.is_win]
        losers = [s for s, t in valid if not t.is_win]
        mean_w = sum(winners) / len(winners) if winners else 0.0
        mean_l = sum(losers) / len(losers) if losers else 0.0
        xs = [s for s, _ in valid]
        win_flags = [1.0 if t.is_win else 0.0 for _, t in valid]
        pnls = [t.net_pnl for _, t in valid]
        corr_win = _pearson(xs, win_flags)
        corr_pnl_raw = _pearson(xs, pnls)
        rank_score = abs(corr_win) + abs(corr_pnl_raw)
        results.append(FeatureImportanceResult(
            dimension=dim, trade_count=len(valid), mean_score_winners=mean_w, mean_score_losers=mean_l,
            mean_score_diff=mean_w - mean_l, corr_with_win=corr_win, corr_with_net_pnl=corr_pnl_raw,
            rank_score=rank_score, verdict=_verdict(rank_score),
        ))
    results.sort(key=lambda r: -r.rank_score)
    return results
