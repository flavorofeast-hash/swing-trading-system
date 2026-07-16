"""Data structures shared by the backtest engine, walk-forward
harness, Monte Carlo engine, metrics, failure analysis, and reporting
modules. Kept dependency-free (no engine imports) so every other
module in src/backtest/ can import these without a cycle.
"""
from dataclasses import dataclass, field
from datetime import date
from typing import Dict, List, Optional


@dataclass
class Trade:
    """One complete, closed round trip. Every field needed to
    recompute every performance metric and every explainability/
    failure-analysis question ("why did this lose", "what sector",
    "what regime") lives on the trade itself -- nothing is
    reconstructed later from a side table."""
    symbol: str
    entry_date: date
    entry_price: float           # actual filled price, after slippage
    exit_date: date
    exit_price: float             # actual filled price, after slippage
    shares: int
    exit_reason: str              # STOP_LOSS / TARGET_1 / TARGET_2 / TARGET_3 / TRAILING_STOP / END_OF_BACKTEST
    stop_loss_initial: float
    target_1: float
    target_2: float
    target_3: float
    planned_risk_reward: float
    gross_pnl: float
    entry_costs: float
    exit_costs: float
    net_pnl: float
    net_pnl_pct_of_allocation: float   # net_pnl / (entry_price * shares)
    holding_days: int
    sector: str
    regime_at_entry: str
    composite_score_at_entry: float
    confidence_at_entry: int
    capital_at_risk: float
    partial_fill: bool = False
    entry_gap_pct: float = 0.0    # % gap between the signal's reference close and the actual next-open fill
    dimension_scores_at_entry: Dict[str, float] = field(default_factory=dict)
    # ^ M4.5 addition: the exact per-dimension (trend/momentum/volume/relative_
    # strength/sector_strength/breakout_quality/volatility/liquidity/risk_reward)
    # scores src/selection/scoring.py computed for THIS candidate on its signal
    # day, straight from TradeRecommendation.dimension_scores -- captured purely
    # for M4.5's feature-importance/root-cause research, never fed back into any
    # filter or scoring decision. Pure additive instrumentation, not a strategy
    # change: M3's scoring/selection logic is untouched.

    @property
    def total_costs(self) -> float:
        return self.entry_costs + self.exit_costs

    @property
    def is_win(self) -> bool:
        return self.net_pnl > 0


@dataclass
class RejectionEvent:
    """One (date, symbol) rejection, kept for failure analysis'
    "most common rejection reasons" and for auditing that the pipeline
    ran rather than silently skipped days."""
    as_of: date
    symbol: str
    stage: str
    reason: str


@dataclass
class EquityPoint:
    as_of: date
    equity: float
    cash: float
    positions_value: float
    open_positions: int
    regime: str


@dataclass
class BacktestResult:
    start_date: date
    end_date: date
    initial_capital: float
    final_equity: float
    trades: List[Trade] = field(default_factory=list)
    equity_curve: List[EquityPoint] = field(default_factory=list)
    rejections: List[RejectionEvent] = field(default_factory=list)
    missed_entries: List[Dict] = field(default_factory=list)
    warnings: List[str] = field(default_factory=list)
    benchmark_equity_curve: List[EquityPoint] = field(default_factory=list)

    @property
    def num_trades(self) -> int:
        return len(self.trades)
