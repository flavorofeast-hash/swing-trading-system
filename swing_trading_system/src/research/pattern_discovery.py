"""M4.5 pattern discovery: buckets the 56 real trades by regime,
sector, holding period, volatility fit, confidence, and entry month,
and reports each bucket's trade count, win rate, and P&L -- the
"most/worst profitable X" answers M4.5's spec asks for directly.

Every bucket function returns ALL buckets sorted best-to-worst by
average net P&L (not just a top-N excerpt, unlike M4's
failure_analysis.py) so both "best" and "worst" can be read off the
same list. Sample-size caveats are the caller's responsibility to
surface (see the report's own text) -- this module only counts and
sorts, it does not claim significance.
"""
from collections import defaultdict
from dataclasses import dataclass
from typing import Callable, List

from src.backtest.models import Trade


@dataclass
class BucketStat:
    bucket: str
    trade_count: int
    win_rate_pct: float
    total_net_pnl: float
    avg_net_pnl: float


def _bucket_stats(trades: List[Trade], key_fn: Callable[[Trade], str]) -> List[BucketStat]:
    groups = defaultdict(list)
    for t in trades:
        groups[key_fn(t)].append(t)
    out = []
    for key, ts in groups.items():
        wins = sum(1 for t in ts if t.is_win)
        total = sum(t.net_pnl for t in ts)
        out.append(BucketStat(bucket=key, trade_count=len(ts), win_rate_pct=wins / len(ts) * 100,
                               total_net_pnl=total, avg_net_pnl=total / len(ts)))
    out.sort(key=lambda b: -b.avg_net_pnl)
    return out


def holding_period_bucket(days: int) -> str:
    if days <= 10:
        return "0-10 sessions"
    if days <= 20:
        return "11-20 sessions"
    if days <= 30:
        return "21-30 sessions"
    return "31+ sessions"


def volatility_fit_bucket(vol_score: float) -> str:
    if vol_score < 40:
        return "Poor fit (<40)"
    if vol_score < 70:
        return "Medium fit (40-70)"
    return "Good fit (70-100)"


def confidence_bucket(conf: int) -> str:
    if conf < 50:
        return "<50"
    if conf < 70:
        return "50-69"
    return "70+"


def by_regime(trades: List[Trade]) -> List[BucketStat]:
    return _bucket_stats(trades, lambda t: t.regime_at_entry)


def by_sector(trades: List[Trade]) -> List[BucketStat]:
    return _bucket_stats(trades, lambda t: t.sector)


def by_holding_period(trades: List[Trade]) -> List[BucketStat]:
    return _bucket_stats(trades, lambda t: holding_period_bucket(t.holding_days))


def by_volatility_fit(trades: List[Trade]) -> List[BucketStat]:
    return _bucket_stats(trades, lambda t: volatility_fit_bucket(t.dimension_scores_at_entry.get("volatility", 50.0)))


def by_confidence(trades: List[Trade]) -> List[BucketStat]:
    return _bucket_stats(trades, lambda t: confidence_bucket(t.confidence_at_entry))


def by_entry_month(trades: List[Trade]) -> List[BucketStat]:
    return _bucket_stats(trades, lambda t: f"{t.entry_date.year:04d}-{t.entry_date.month:02d}")


def common_winner_loser_characteristics(trades: List[Trade]) -> dict:
    """A compact summary of average dimension scores, confidence,
    composite score, and holding period, split winners vs. losers --
    the raw numbers behind any "winning trades tend to have X" claim."""
    winners = [t for t in trades if t.is_win]
    losers = [t for t in trades if not t.is_win]

    def _avg(ts, fn):
        vals = [fn(t) for t in ts]
        return sum(vals) / len(vals) if vals else 0.0

    dims = ["trend", "momentum", "volume", "relative_strength", "sector_strength",
            "breakout_quality", "volatility", "liquidity", "risk_reward"]
    result = {
        "winners_count": len(winners), "losers_count": len(losers),
        "avg_composite_score": {"winners": _avg(winners, lambda t: t.composite_score_at_entry),
                                 "losers": _avg(losers, lambda t: t.composite_score_at_entry)},
        "avg_confidence": {"winners": _avg(winners, lambda t: t.confidence_at_entry),
                            "losers": _avg(losers, lambda t: t.confidence_at_entry)},
        "avg_holding_days": {"winners": _avg(winners, lambda t: t.holding_days),
                              "losers": _avg(losers, lambda t: t.holding_days)},
        "avg_entry_gap_pct": {"winners": _avg(winners, lambda t: abs(t.entry_gap_pct)),
                               "losers": _avg(losers, lambda t: abs(t.entry_gap_pct))},
    }
    for dim in dims:
        result[f"avg_{dim}_score"] = {
            "winners": _avg(winners, lambda t: t.dimension_scores_at_entry.get(dim, 50.0)),
            "losers": _avg(losers, lambda t: t.dimension_scores_at_entry.get(dim, 50.0)),
        }
    return result
