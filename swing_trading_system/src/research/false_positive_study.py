"""M4.5 false-positive study: for each of M3's 9 scoring dimensions,
sweeps a set of hypothetical minimum-score thresholds and measures
what WOULD have happened to the realized 56-trade sample had that
threshold been enforced at entry -- how many losing trades it would
have filtered out (good), and how many winning trades it would have
also filtered out as collateral damage (the cost), netted into a
single Rs figure.

This is explicitly a what-if measurement, not a proposal: no threshold
here is written back into src/selection/config.py, and this module
changes no filter. It exists to quantify the trade-off M4.5 asks for
("would that filter also eliminate profitable trades? Quantify the
trade-off"), so a future refinement phase has real numbers to reason
from instead of intuition.
"""
from dataclasses import dataclass
from typing import List, Tuple

from src.backtest.models import Trade

DEFAULT_THRESHOLDS: Tuple[float, ...] = (40.0, 50.0, 60.0, 70.0)


@dataclass
class FilterTradeoff:
    dimension: str
    threshold: float
    losers_eliminated: int
    winners_eliminated: int
    losers_total_trades: int
    winners_total_trades: int
    net_pnl_of_eliminated_losers: float   # negative (these were losing trades)
    net_pnl_of_eliminated_winners: float  # positive (these were winning trades)
    net_effect_rs: float                  # +ve = this threshold would have HELPED overall P&L


def evaluate_threshold(trades: List[Trade], dimension: str, threshold: float) -> FilterTradeoff:
    losers_total = [t for t in trades if not t.is_win]
    winners_total = [t for t in trades if t.is_win]
    eliminated = [t for t in trades if t.dimension_scores_at_entry.get(dimension, 100.0) < threshold]
    elim_losers = [t for t in eliminated if not t.is_win]
    elim_winners = [t for t in eliminated if t.is_win]
    pnl_losers = sum(t.net_pnl for t in elim_losers)
    pnl_winners = sum(t.net_pnl for t in elim_winners)
    return FilterTradeoff(
        dimension=dimension, threshold=threshold,
        losers_eliminated=len(elim_losers), winners_eliminated=len(elim_winners),
        losers_total_trades=len(losers_total), winners_total_trades=len(winners_total),
        net_pnl_of_eliminated_losers=pnl_losers, net_pnl_of_eliminated_winners=pnl_winners,
        net_effect_rs=-(pnl_losers + pnl_winners),
    )


def sweep_thresholds(trades: List[Trade], dimension: str,
                      thresholds: Tuple[float, ...] = DEFAULT_THRESHOLDS) -> List[FilterTradeoff]:
    return [evaluate_threshold(trades, dimension, th) for th in thresholds]


def best_tradeoff_per_dimension(trades: List[Trade], dimensions: List[str],
                                 thresholds: Tuple[float, ...] = DEFAULT_THRESHOLDS) -> List[FilterTradeoff]:
    """For each dimension, the single threshold (among `thresholds`)
    with the largest positive net_effect_rs -- i.e. the best-case,
    still-hypothetical filter for that dimension."""
    best = []
    for dim in dimensions:
        variants = sweep_thresholds(trades, dim, thresholds)
        best.append(max(variants, key=lambda v: v.net_effect_rs))
    best.sort(key=lambda v: -v.net_effect_rs)
    return best
