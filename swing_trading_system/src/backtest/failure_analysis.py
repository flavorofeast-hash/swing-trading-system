"""Automated failure analysis: every question the M4 spec asks
("largest losses, worst months, worst years, worst market conditions,
worst sectors, most common rejection reasons, most common losing
patterns") answered directly from the same BacktestResult metrics.py
consumes -- no separate data source, no re-running anything.
"""
from collections import Counter
from dataclasses import dataclass, field
from typing import Dict, List, Tuple

from src.backtest.models import BacktestResult, Trade
from src.backtest.metrics import monthly_returns_table


@dataclass
class GroupStat:
    key: str
    total_net_pnl: float
    trade_count: int
    win_rate_pct: float
    avg_net_pnl: float


@dataclass
class FailureAnalysis:
    largest_losses: List[Trade] = field(default_factory=list)
    largest_wins: List[Trade] = field(default_factory=list)
    worst_months: List[Tuple[str, float]] = field(default_factory=list)
    worst_years: List[Tuple[str, float]] = field(default_factory=list)
    worst_regimes: List[GroupStat] = field(default_factory=list)
    worst_sectors: List[GroupStat] = field(default_factory=list)
    most_common_rejection_reasons: List[Tuple[str, int]] = field(default_factory=list)
    losing_pattern_notes: List[str] = field(default_factory=list)


def _yearly_returns(equity_curve) -> Dict[str, float]:
    if not equity_curve:
        return {}
    by_year_last = {}
    for p in equity_curve:
        by_year_last[str(p.as_of.year)] = p
    years = sorted(by_year_last.keys())
    result = {}
    prev_equity = equity_curve[0].equity
    for y in years:
        cur_equity = by_year_last[y].equity
        result[y] = ((cur_equity - prev_equity) / prev_equity * 100) if prev_equity > 0 else 0.0
        prev_equity = cur_equity
    return result


def _group_stats(trades: List[Trade], key_fn, top_n: int) -> List[GroupStat]:
    groups: Dict[str, List[Trade]] = {}
    for t in trades:
        groups.setdefault(key_fn(t), []).append(t)
    stats = []
    for key, ts in groups.items():
        total = sum(t.net_pnl for t in ts)
        wins = sum(1 for t in ts if t.net_pnl > 0)
        stats.append(GroupStat(key=key, total_net_pnl=total, trade_count=len(ts),
                                win_rate_pct=(wins / len(ts) * 100) if ts else 0.0,
                                avg_net_pnl=total / len(ts) if ts else 0.0))
    stats.sort(key=lambda g: g.total_net_pnl)
    return stats[:top_n]


def analyze(result: BacktestResult, top_n: int = 5) -> FailureAnalysis:
    trades = result.trades
    sorted_by_pnl = sorted(trades, key=lambda t: t.net_pnl)
    largest_losses = sorted_by_pnl[:top_n]
    largest_wins = list(reversed(sorted_by_pnl[-top_n:])) if trades else []

    monthly = monthly_returns_table(result.equity_curve)
    worst_months = sorted(monthly.items(), key=lambda kv: kv[1])[:top_n]

    yearly = _yearly_returns(result.equity_curve)
    worst_years = sorted(yearly.items(), key=lambda kv: kv[1])[:top_n]

    worst_regimes = _group_stats(trades, lambda t: t.regime_at_entry, top_n)
    worst_sectors = _group_stats(trades, lambda t: t.sector, top_n)

    rejection_counts = Counter(r.reason for r in result.rejections)
    most_common_rejections = rejection_counts.most_common(top_n)

    notes = []
    losers = [t for t in trades if t.net_pnl <= 0]
    winners = [t for t in trades if t.net_pnl > 0]
    if losers:
        stop_losses = sum(1 for t in losers if t.exit_reason == "STOP_LOSS")
        notes.append(f"{stop_losses}/{len(losers)} losing trades ({stop_losses/len(losers)*100:.0f}%) "
                      f"exited via STOP_LOSS rather than a forced end-of-backtest close.")
        avg_hold_loss = sum(t.holding_days for t in losers) / len(losers)
        avg_hold_win = sum(t.holding_days for t in winners) / len(winners) if winners else 0.0
        notes.append(f"Average holding period: {avg_hold_loss:.1f} sessions for losers vs "
                      f"{avg_hold_win:.1f} sessions for winners.")
        gap_losers = [t for t in losers if abs(t.entry_gap_pct) > 0.5]
        if gap_losers:
            notes.append(f"{len(gap_losers)}/{len(losers)} losing trades entered on a session with a "
                          f"gap open beyond 0.5% -- entry timing/slippage may be a contributing factor.")
        low_conf_losers = sum(1 for t in losers if t.confidence_at_entry < 50)
        if losers:
            notes.append(f"{low_conf_losers}/{len(losers)} losing trades had an entry confidence score "
                          f"below 50/100 -- confidence appears {'weakly' if low_conf_losers/len(losers) < 0.5 else 'meaningfully'} "
                          f"correlated with outcome in this sample.")
    if not trades:
        notes.append("No trades were generated in this window -- failure analysis has nothing to attribute.")

    return FailureAnalysis(
        largest_losses=largest_losses, largest_wins=largest_wins,
        worst_months=worst_months, worst_years=worst_years,
        worst_regimes=worst_regimes, worst_sectors=worst_sectors,
        most_common_rejection_reasons=most_common_rejections,
        losing_pattern_notes=notes,
    )
