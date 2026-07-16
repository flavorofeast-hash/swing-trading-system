"""Synthetic Trade/EquityPoint/BacktestResult builders shared by the
M4 test suite -- lets metrics, Monte Carlo, walk-forward, failure
analysis, and reporting tests use hand-computable fixtures instead of
depending on a live database or a 496-day backtest run."""
from datetime import date, timedelta
from typing import List, Optional

from src.backtest.models import BacktestResult, EquityPoint, RejectionEvent, Trade


def make_trade(symbol="TEST", entry_date=date(2024, 1, 1), exit_date=date(2024, 1, 10),
                entry_price=100.0, exit_price=110.0, shares=10, exit_reason="TARGET_1",
                stop_loss_initial=90.0, target_1=110.0, target_2=120.0, target_3=130.0,
                planned_risk_reward=2.0, entry_costs=20.0, exit_costs=20.0,
                sector="IT", regime_at_entry="BULL", composite_score_at_entry=75.0,
                confidence_at_entry=80, capital_at_risk=1000.0, partial_fill=False,
                entry_gap_pct=0.0, dimension_scores_at_entry=None) -> Trade:
    gross_pnl = (exit_price - entry_price) * shares
    net_pnl = gross_pnl - entry_costs - exit_costs
    allocation = entry_price * shares
    return Trade(
        symbol=symbol, entry_date=entry_date, entry_price=entry_price, exit_date=exit_date,
        exit_price=exit_price, shares=shares, exit_reason=exit_reason,
        stop_loss_initial=stop_loss_initial, target_1=target_1, target_2=target_2, target_3=target_3,
        planned_risk_reward=planned_risk_reward, gross_pnl=gross_pnl, entry_costs=entry_costs,
        exit_costs=exit_costs, net_pnl=net_pnl,
        net_pnl_pct_of_allocation=(net_pnl / allocation * 100) if allocation else 0.0,
        holding_days=(exit_date - entry_date).days, sector=sector, regime_at_entry=regime_at_entry,
        composite_score_at_entry=composite_score_at_entry, confidence_at_entry=confidence_at_entry,
        capital_at_risk=capital_at_risk, partial_fill=partial_fill, entry_gap_pct=entry_gap_pct,
        dimension_scores_at_entry=dimension_scores_at_entry or {},
    )


def make_equity_curve(start_date: date, values: List[float], regime="BULL") -> List[EquityPoint]:
    """One EquityPoint per business day starting at start_date, one per
    value in `values` (already-computed equity levels)."""
    curve = []
    d = start_date
    for v in values:
        curve.append(EquityPoint(as_of=d, equity=v, cash=v, positions_value=0.0,
                                  open_positions=0, regime=regime))
        d = d + timedelta(days=1)
    return curve


def make_result(trades: Optional[List[Trade]] = None, equity_values: Optional[List[float]] = None,
                 initial_capital: float = 100_000.0, start_date=date(2024, 1, 1),
                 rejections: Optional[List[RejectionEvent]] = None,
                 benchmark_values: Optional[List[float]] = None) -> BacktestResult:
    trades = trades or []
    equity_values = equity_values or [initial_capital]
    curve = make_equity_curve(start_date, equity_values)
    bench_curve = make_equity_curve(start_date, benchmark_values) if benchmark_values else []
    return BacktestResult(
        start_date=curve[0].as_of, end_date=curve[-1].as_of, initial_capital=initial_capital,
        final_equity=curve[-1].equity, trades=trades, equity_curve=curve,
        rejections=rejections or [], missed_entries=[], warnings=[],
        benchmark_equity_curve=bench_curve,
    )
