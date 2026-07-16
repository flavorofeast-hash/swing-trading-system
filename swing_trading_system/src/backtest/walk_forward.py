"""Walk-forward / rolling / expanding window validation.

METHODOLOGY NOTE (read this before the numbers):
Classic walk-forward analysis exists to guard against overfitting a
FITTED model: you tune parameters on a training window, then check
whether performance holds up on the following out-of-sample window,
repeating (rolling or expanding) across the whole history. M4's
mission statement is explicit that this project does the opposite of
fitting: "Do not attempt to improve the strategy during M4... do not
optimize to meet arbitrary targets." The Stock Selection Engine's
thresholds (M3) were set by domain reasoning, not by fitting them to
this price history, and this module must not re-fit them either.

So walk-forward here answers a narrower, still-meaningful question:
given the ONE fixed, unoptimized, no-look-ahead backtest already run
end-to-end over the full available history (src/backtest/engine.py's
BacktestResult), is its edge (or lack of one) CONSISTENT when the same
continuous result is sliced into successive out-of-sample windows, or
does performance swing wildly from window to window? Consistency
across windows is evidence of a real, stable effect; wide swings (sign
flips, order-of-magnitude changes in CAGR/Sharpe) are evidence the
full-period number is dominated by a few lucky/unlucky trades or a
single regime, i.e. fragility.

Two window families are built from the SAME underlying equity curve
and trade list (re-running the engine per fold would be redundant
here, since there is no fitting step whose leakage a per-fold re-run
would guard against; slicing the one already-computed, already
look-ahead-free result is both cheaper and no less valid for this
purpose):
  * Rolling window folds: fixed-length (WF_ROLLING_TRAIN_DAYS-anchored)
    non-overlapping test windows of WF_TEST_WINDOW_DAYS each, advancing
    by WF_STEP_DAYS -- "does a recent slice look like other recent
    slices?"
  * Expanding window folds: cumulative windows from day 0 out to a
    growing endpoint -- "does the headline number stabilize as more
    data is included, or does it keep swinging as each new chunk is
    added?"
"Out-of-sample validation" here is a structural property, not a
separate computation: the underlying BacktestResult was produced by
src/backtest/engine.py's day-by-day loop, which only ever acts on
session T+1 data using session T's close (see config.py's
ENTRY_EXECUTES_AT_NEXT_SESSION_OPEN) -- every fold sliced from it is
therefore already out-of-sample with respect to the signals that
generated its trades, by construction of the engine, not by a
train/test split applied after the fact.

KNOWN LIMITATION: with ~500 real trading sessions total (2024-07-02 to
2026-07-02, no network access to backfill further), this produces only
~5 rolling/expanding folds, each covering one market cycle at most --
too few folds, spanning too little regime diversity, to make a
strong statistical claim either way. This module reports what the
available data shows and says so plainly; it does not pretend 5 folds
of 2 years of data is a substitute for the 5-10+ year, multi-cycle
walk-forward validation an institutional allocator would ultimately
want. See Known Limitations in the M4 completion report.
"""
import statistics
from dataclasses import dataclass, field
from datetime import date
from typing import List, Optional

from src.backtest import config
from src.backtest.metrics import PerformanceMetrics, compute_metrics
from src.backtest.models import BacktestResult


@dataclass
class WindowFold:
    fold_index: int
    window_start: date
    window_end: date
    trading_days: int
    metrics: PerformanceMetrics


@dataclass
class FoldStability:
    """Fold-to-fold dispersion of a single metric -- the actual
    "robust vs fragile" signal for that metric."""
    metric_name: str
    fold_values: List[float] = field(default_factory=list)
    mean: float = 0.0
    stdev: float = 0.0
    min_value: float = 0.0
    max_value: float = 0.0
    sign_flips: int = 0   # number of times consecutive folds disagree on profit/loss sign


@dataclass
class WalkForwardReport:
    methodology_note: str
    num_rolling_folds: int
    num_expanding_folds: int
    rolling_folds: List[WindowFold] = field(default_factory=list)
    expanding_folds: List[WindowFold] = field(default_factory=list)
    rolling_stability: List[FoldStability] = field(default_factory=list)
    warnings: List[str] = field(default_factory=list)


def _slice_result(result: BacktestResult, start_date: date, end_date: date) -> Optional[BacktestResult]:
    """Builds a standalone BacktestResult covering only [start_date,
    end_date] of an already-computed result, re-based so the fold's OWN
    metrics (its incremental performance) are measured -- initial
    capital for the fold is the strategy's actual equity at the start
    of the window (capital carried over from everything before it),
    not the original day-1 capital. Trades are attributed to a fold by
    exit_date (the day their P&L is realized)."""
    curve = [p for p in result.equity_curve if start_date <= p.as_of <= end_date]
    if not curve:
        return None
    trades = [t for t in result.trades if start_date <= t.exit_date <= end_date]
    bench = [p for p in result.benchmark_equity_curve if start_date <= p.as_of <= end_date]
    return BacktestResult(
        start_date=start_date, end_date=end_date,
        initial_capital=curve[0].equity, final_equity=curve[-1].equity,
        trades=trades, equity_curve=curve, rejections=[], missed_entries=[],
        warnings=[], benchmark_equity_curve=bench,
    )


def rolling_window_folds(result: BacktestResult,
                          train_days: int = config.WF_ROLLING_TRAIN_DAYS,
                          test_days: int = config.WF_TEST_WINDOW_DAYS,
                          step_days: int = config.WF_STEP_DAYS) -> List[WindowFold]:
    """Fixed-length, non-overlapping out-of-sample windows: the first
    `train_days` sessions are a warm-up anchor (already reflected in
    the continuous equity curve/indicator history, not re-run here),
    then every `step_days` a new `test_days`-long fold is measured."""
    dates = [p.as_of for p in result.equity_curve]
    folds = []
    start_idx = train_days
    fold_idx = 0
    while start_idx + test_days <= len(dates):
        s, e = dates[start_idx], dates[start_idx + test_days - 1]
        sub = _slice_result(result, s, e)
        if sub is not None:
            folds.append(WindowFold(fold_index=fold_idx, window_start=s, window_end=e,
                                     trading_days=len(sub.equity_curve), metrics=compute_metrics(sub)))
            fold_idx += 1
        start_idx += step_days
    return folds


def expanding_window_folds(result: BacktestResult,
                            min_train_days: int = config.WF_MIN_TRAIN_DAYS,
                            test_days: int = config.WF_TEST_WINDOW_DAYS,
                            step_days: int = config.WF_STEP_DAYS) -> List[WindowFold]:
    """Cumulative windows from day 0 out to a growing endpoint -- each
    fold includes everything the previous fold did, plus one more
    `step_days`-sized chunk. Tests whether the headline metrics settle
    down (robust) or keep swinging (fragile) as more history accumulates."""
    dates = [p.as_of for p in result.equity_curve]
    folds = []
    end_idx = min_train_days + test_days
    fold_idx = 0
    while end_idx <= len(dates):
        s, e = dates[0], dates[end_idx - 1]
        sub = _slice_result(result, s, e)
        if sub is not None:
            folds.append(WindowFold(fold_index=fold_idx, window_start=s, window_end=e,
                                     trading_days=len(sub.equity_curve), metrics=compute_metrics(sub)))
            fold_idx += 1
        end_idx += step_days
    return folds


def _stability(folds: List[WindowFold], metric_name: str) -> FoldStability:
    values = [getattr(f.metrics, metric_name) for f in folds]
    sign_flips = sum(1 for i in range(1, len(values))
                      if (values[i] > 0) != (values[i - 1] > 0) and values[i] != 0 and values[i - 1] != 0)
    return FoldStability(
        metric_name=metric_name, fold_values=values,
        mean=statistics.mean(values) if values else 0.0,
        stdev=statistics.stdev(values) if len(values) > 1 else 0.0,
        min_value=min(values) if values else 0.0,
        max_value=max(values) if values else 0.0,
        sign_flips=sign_flips,
    )


def run_walk_forward_validation(result: BacktestResult) -> WalkForwardReport:
    rolling = rolling_window_folds(result)
    expanding = expanding_window_folds(result)

    warnings = []
    if len(rolling) < 3:
        warnings.append(
            f"Only {len(rolling)} rolling out-of-sample fold(s) available from the ~"
            f"{len(result.equity_curve)}-session history in this sandbox. This is too few "
            f"folds to draw a confident robust-vs-fragile conclusion from fold dispersion "
            f"alone -- treat the stability figures below as directional, not definitive."
        )

    stability_metrics = ["cagr_pct", "sharpe_ratio", "max_drawdown_pct", "profit_factor",
                          "win_rate_pct", "total_return_pct"]
    rolling_stability = [_stability(rolling, m) for m in stability_metrics] if rolling else []

    return WalkForwardReport(
        methodology_note=(
            "Rolling and expanding folds are sliced from a single, already-run, "
            "no-look-ahead-by-construction backtest (see module docstring) -- no "
            "parameters were re-fit per fold, consistent with M4's 'do not optimize' mandate."
        ),
        num_rolling_folds=len(rolling), num_expanding_folds=len(expanding),
        rolling_folds=rolling, expanding_folds=expanding,
        rolling_stability=rolling_stability, warnings=warnings,
    )
