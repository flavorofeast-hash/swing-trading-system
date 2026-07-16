"""Performance metrics -- every number here is computed directly from
a BacktestResult (trades + equity curve), never assumed or fitted.
Every formula is standard and documented; this module has no
knowledge of the strategy's internals, only of P&L and equity time
series, so it applies identically to any BacktestResult (a full run,
a walk-forward fold, a sensitivity variant, or a Monte Carlo resample).
"""
import math
from dataclasses import dataclass, field
from datetime import date
from typing import Dict, List, Optional

from src.backtest.models import BacktestResult, EquityPoint, Trade

TRADING_DAYS_PER_YEAR = 252
RISK_FREE_RATE_ANNUAL_PCT = 0.0   # excess-return convention: 0% risk-free
                                    # baseline, documented assumption --
                                    # no live risk-free-rate feed exists
                                    # in this sandbox (same class of gap
                                    # as FII/DII/corporate actions).


@dataclass
class PerformanceMetrics:
    start_date: Optional[date]
    end_date: Optional[date]
    initial_capital: float
    final_equity: float
    total_return_pct: float
    cagr_pct: float
    annualized_volatility_pct: float
    sharpe_ratio: float
    sortino_ratio: float
    calmar_ratio: float
    max_drawdown_pct: float
    max_drawdown_rs: float
    recovery_factor: float
    profit_factor: float
    expectancy_rs: float
    expectancy_pct_of_capital: float
    total_trades: int
    winning_trades: int
    losing_trades: int
    win_rate_pct: float
    avg_win_rs: float
    avg_loss_rs: float
    largest_win_rs: float
    largest_loss_rs: float
    avg_holding_days: float
    max_consecutive_wins: int
    max_consecutive_losses: int
    exposure_pct: float
    avg_capital_utilization_pct: float
    benchmark_total_return_pct: float
    benchmark_cagr_pct: float
    alpha_pct: float
    monthly_returns: Dict[str, float] = field(default_factory=dict)


def _years_between(start: date, end: date) -> float:
    days = (end - start).days
    return max(days / 365.25, 1 / 365.25)


def _cagr(initial: float, final: float, years: float) -> float:
    if initial <= 0 or years <= 0:
        return 0.0
    if final <= 0:
        return -100.0
    return (((final / initial) ** (1 / years)) - 1) * 100


def _daily_returns(equity_curve: List[EquityPoint]) -> List[float]:
    rets = []
    for i in range(1, len(equity_curve)):
        prev, cur = equity_curve[i - 1].equity, equity_curve[i].equity
        if prev > 0:
            rets.append((cur - prev) / prev)
    return rets


def _max_drawdown(equity_curve: List[EquityPoint]) -> (float, float):
    """Returns (max_drawdown_pct, max_drawdown_rs), both positive
    numbers representing the size of the worst peak-to-trough decline."""
    if not equity_curve:
        return 0.0, 0.0
    peak = equity_curve[0].equity
    max_dd_pct = 0.0
    max_dd_rs = 0.0
    for p in equity_curve:
        if p.equity > peak:
            peak = p.equity
        if peak > 0:
            dd_pct = (peak - p.equity) / peak * 100
            dd_rs = peak - p.equity
            if dd_pct > max_dd_pct:
                max_dd_pct = dd_pct
                max_dd_rs = dd_rs
    return max_dd_pct, max_dd_rs


def drawdown_series(equity_curve: List[EquityPoint]) -> List[float]:
    """Full running-drawdown-% series, same length as equity_curve --
    used by the reporting module's drawdown curve chart."""
    if not equity_curve:
        return []
    peak = equity_curve[0].equity
    series = []
    for p in equity_curve:
        if p.equity > peak:
            peak = p.equity
        series.append((peak - p.equity) / peak * 100 if peak > 0 else 0.0)
    return series


def _max_consecutive(trades: List[Trade], win: bool) -> int:
    best = cur = 0
    for t in trades:
        is_win = t.net_pnl > 0
        if is_win == win:
            cur += 1
            best = max(best, cur)
        else:
            cur = 0
    return best


def monthly_returns_table(equity_curve: List[EquityPoint]) -> Dict[str, float]:
    """Month-end-to-month-end % return, keyed 'YYYY-MM' -- the raw
    data behind the Monthly Returns Heatmap."""
    if not equity_curve:
        return {}
    by_month_last: Dict[str, EquityPoint] = {}
    for p in equity_curve:
        key = f"{p.as_of.year:04d}-{p.as_of.month:02d}"
        by_month_last[key] = p   # last write per month wins since curve is chronological
    months = sorted(by_month_last.keys())
    result = {}
    prev_equity = equity_curve[0].equity
    for m in months:
        cur_equity = by_month_last[m].equity
        result[m] = ((cur_equity - prev_equity) / prev_equity * 100) if prev_equity > 0 else 0.0
        prev_equity = cur_equity
    return result


def compute_metrics(result: BacktestResult) -> PerformanceMetrics:
    trades = result.trades
    curve = result.equity_curve
    start = result.start_date
    end = result.end_date
    years = _years_between(start, end) if start and end else 1.0

    total_return_pct = ((result.final_equity - result.initial_capital) / result.initial_capital * 100
                         if result.initial_capital else 0.0)
    cagr = _cagr(result.initial_capital, result.final_equity, years)

    daily_rets = _daily_returns(curve)
    if daily_rets:
        mean_r = sum(daily_rets) / len(daily_rets)
        var_r = sum((r - mean_r) ** 2 for r in daily_rets) / len(daily_rets)
        std_r = math.sqrt(var_r)
        downside = [r for r in daily_rets if r < 0]
        downside_std = math.sqrt(sum(r ** 2 for r in downside) / len(downside)) if downside else 0.0
        annualized_vol = std_r * math.sqrt(TRADING_DAYS_PER_YEAR) * 100
        sharpe = (mean_r / std_r * math.sqrt(TRADING_DAYS_PER_YEAR)) if std_r > 0 else 0.0
        sortino = (mean_r / downside_std * math.sqrt(TRADING_DAYS_PER_YEAR)) if downside_std > 0 else 0.0
    else:
        annualized_vol = sharpe = sortino = 0.0

    max_dd_pct, max_dd_rs = _max_drawdown(curve)
    calmar = (cagr / max_dd_pct) if max_dd_pct > 0 else 0.0
    net_profit = result.final_equity - result.initial_capital
    recovery_factor = (net_profit / max_dd_rs) if max_dd_rs > 0 else 0.0

    wins = [t for t in trades if t.net_pnl > 0]
    losses = [t for t in trades if t.net_pnl <= 0]
    gross_profit = sum(t.net_pnl for t in wins)
    gross_loss = abs(sum(t.net_pnl for t in losses))
    profit_factor = (gross_profit / gross_loss) if gross_loss > 0 else (float("inf") if gross_profit > 0 else 0.0)

    win_rate = (len(wins) / len(trades) * 100) if trades else 0.0
    avg_win = (gross_profit / len(wins)) if wins else 0.0
    avg_loss = (gross_loss / len(losses)) if losses else 0.0
    expectancy = (sum(t.net_pnl for t in trades) / len(trades)) if trades else 0.0
    expectancy_pct = (expectancy / result.initial_capital * 100) if result.initial_capital else 0.0

    largest_win = max((t.net_pnl for t in wins), default=0.0)
    largest_loss = min((t.net_pnl for t in losses), default=0.0)
    avg_holding = (sum(t.holding_days for t in trades) / len(trades)) if trades else 0.0

    exposure_pct = (sum(1 for p in curve if p.open_positions > 0) / len(curve) * 100) if curve else 0.0
    avg_utilization = (sum((p.positions_value / p.equity * 100) if p.equity > 0 else 0.0 for p in curve) / len(curve)
                        if curve else 0.0)

    bench = result.benchmark_equity_curve
    if bench:
        bench_total_return = ((bench[-1].equity - bench[0].equity) / bench[0].equity * 100) if bench[0].equity else 0.0
        bench_cagr = _cagr(bench[0].equity, bench[-1].equity, years)
    else:
        bench_total_return = bench_cagr = 0.0
    alpha = cagr - bench_cagr

    return PerformanceMetrics(
        start_date=start, end_date=end, initial_capital=result.initial_capital, final_equity=result.final_equity,
        total_return_pct=total_return_pct, cagr_pct=cagr, annualized_volatility_pct=annualized_vol,
        sharpe_ratio=sharpe, sortino_ratio=sortino, calmar_ratio=calmar,
        max_drawdown_pct=max_dd_pct, max_drawdown_rs=max_dd_rs, recovery_factor=recovery_factor,
        profit_factor=profit_factor, expectancy_rs=expectancy, expectancy_pct_of_capital=expectancy_pct,
        total_trades=len(trades), winning_trades=len(wins), losing_trades=len(losses), win_rate_pct=win_rate,
        avg_win_rs=avg_win, avg_loss_rs=avg_loss, largest_win_rs=largest_win, largest_loss_rs=largest_loss,
        avg_holding_days=avg_holding,
        max_consecutive_wins=_max_consecutive(trades, True), max_consecutive_losses=_max_consecutive(trades, False),
        exposure_pct=exposure_pct, avg_capital_utilization_pct=avg_utilization,
        benchmark_total_return_pct=bench_total_return, benchmark_cagr_pct=bench_cagr, alpha_pct=alpha,
        monthly_returns=monthly_returns_table(curve),
    )
