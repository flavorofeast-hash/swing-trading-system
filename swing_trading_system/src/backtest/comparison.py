"""M4.6 Comparison Framework -- runs Entry Engine V1 and/or V2 through
the unchanged BacktestEngine / metrics / research-framework modules
and produces a side-by-side report. A pure new consumer of existing,
unmodified modules (src.backtest.engine, src.backtest.metrics,
src.research.pattern_discovery) -- nothing in this file re-implements
any backtest, cost, execution, or metric logic, and nothing in any of
those modules was changed in order to build this.

Per the M4.6 mandate ("NO OPTIMIZATION ... Validation comes
afterwards"), this module is Comparison Readiness infrastructure, not
a validation campaign: it can run V1, V2, or both over any requested
date range and tabulate the requested metrics, but no full-history
validation run (walk-forward, Monte Carlo, or an acceptance-gate
verdict) is executed here -- that stays explicitly deferred to the
Entry Engine V2 design blueprint's own Phase 1-7 migration plan, per
the M4.6 mandate's closing "STOP. Wait for approval before running any
validation."
"""
from dataclasses import dataclass
from datetime import date
from typing import Callable, Dict, List, Optional

from src.backtest.data_feed import BacktestDataFeed
from src.backtest.engine import BacktestEngine
from src.backtest.metrics import PerformanceMetrics, compute_metrics
from src.backtest.models import BacktestResult
from src.research.pattern_discovery import BucketStat, by_regime, by_sector


@dataclass
class EngineRunResult:
    engine_version: str
    result: BacktestResult
    metrics: PerformanceMetrics
    sector_performance: List[BucketStat]
    regime_performance: List[BucketStat]


@dataclass
class ComparisonReport:
    v1: Optional[EngineRunResult] = None
    v2: Optional[EngineRunResult] = None

    def summary_table(self) -> List[Dict]:
        """One row per engine present, covering exactly the fields the
        M4.6 spec requested: Trades, Win Rate, Profit Factor, Sharpe,
        Sortino, Drawdown, CAGR, Expectancy, Holding Period. Sector
        Performance and Regime Performance are per-bucket breakdowns
        (not single scalars), so they are reported separately via each
        EngineRunResult's own sector_performance / regime_performance
        rather than flattened into this row."""
        rows = []
        for run in (self.v1, self.v2):
            if run is None:
                continue
            m = run.metrics
            rows.append({
                "engine": run.engine_version,
                "trades": m.total_trades,
                "win_rate_pct": round(m.win_rate_pct, 2),
                "profit_factor": (round(m.profit_factor, 3) if m.profit_factor != float("inf") else "inf"),
                "sharpe_ratio": round(m.sharpe_ratio, 3),
                "sortino_ratio": round(m.sortino_ratio, 3),
                "max_drawdown_pct": round(m.max_drawdown_pct, 2),
                "cagr_pct": round(m.cagr_pct, 2),
                "expectancy_rs": round(m.expectancy_rs, 2),
                "avg_holding_days": round(m.avg_holding_days, 1),
            })
        return rows

    def delta_table(self) -> Optional[Dict]:
        """V2 minus V1, for every field in summary_table -- only
        meaningful/returned when both engines were run."""
        if self.v1 is None or self.v2 is None:
            return None
        rows = self.summary_table()
        v1_row = next(r for r in rows if r["engine"] == "V1")
        v2_row = next(r for r in rows if r["engine"] == "V2")
        delta = {"engine": "V2 - V1"}
        for key in v1_row:
            if key == "engine":
                continue
            a, b = v1_row[key], v2_row[key]
            delta[key] = (b - a) if isinstance(a, (int, float)) and isinstance(b, (int, float)) else None
        return delta


def _run_one(entry_engine: str, capital: float, universe_symbols: Optional[List[str]],
             start_date: Optional[date], end_date: Optional[date],
             data_feed: Optional[BacktestDataFeed] = None) -> EngineRunResult:
    engine = BacktestEngine(capital=capital, universe_symbols=universe_symbols,
                             data_feed=data_feed, entry_engine=entry_engine)
    result = engine.run(start_date=start_date, end_date=end_date)
    metrics = compute_metrics(result)
    return EngineRunResult(engine_version=entry_engine, result=result, metrics=metrics,
                            sector_performance=by_sector(result.trades),
                            regime_performance=by_regime(result.trades))


def run_v1(capital: float, universe_symbols: Optional[List[str]] = None,
           start_date: Optional[date] = None, end_date: Optional[date] = None,
           data_feed: Optional[BacktestDataFeed] = None) -> EngineRunResult:
    """Run Entry Engine V1 (StockSelectionEngine, unchanged) through
    the unchanged BacktestEngine."""
    return _run_one("V1", capital, universe_symbols, start_date, end_date, data_feed)


def run_v2(capital: float, universe_symbols: Optional[List[str]] = None,
           start_date: Optional[date] = None, end_date: Optional[date] = None,
           data_feed: Optional[BacktestDataFeed] = None) -> EngineRunResult:
    """Run Entry Engine V2 (src.entry_v2.engine.EntryEngineV2) through
    the unchanged BacktestEngine -- same call shape as run_v1, so
    callers can swap one line and get a directly comparable result."""
    return _run_one("V2", capital, universe_symbols, start_date, end_date, data_feed)


def run_both(capital: float, universe_symbols: Optional[List[str]] = None,
             start_date: Optional[date] = None, end_date: Optional[date] = None,
             data_feed_factory: Optional[Callable[[], BacktestDataFeed]] = None) -> ComparisonReport:
    """Runs V1 and V2 over the identical date range, universe, and
    starting capital -- each against its own fresh BacktestEngine /
    BacktestDataFeed instance (two independent, from-scratch runs;
    BacktestEngine/BacktestDataFeed are stateful and are never shared
    or mutated by one run in a way that could leak into the other).

    data_feed_factory: an optional zero-arg callable returning a fresh
    BacktestDataFeed for each run -- useful when the caller wants to
    reuse already-loaded data across both runs for speed. If omitted,
    each run builds its own default BacktestDataFeed(universe_symbols=...)."""
    v1_feed = data_feed_factory() if data_feed_factory else None
    v2_feed = data_feed_factory() if data_feed_factory else None
    v1 = run_v1(capital, universe_symbols, start_date, end_date, data_feed=v1_feed)
    v2 = run_v2(capital, universe_symbols, start_date, end_date, data_feed=v2_feed)
    return ComparisonReport(v1=v1, v2=v2)
