"""Data model for the paper trading package. Every dataclass here is
new, additive territory -- none of them replace or subclass anything
in src/backtest/models.py or src/selection/models.py, though several
fields are deliberately named to match src/backtest/models.py's Trade
so the two are trivially comparable (see
src/paper_trading/promotion_criteria.py's to_backtest_trade adapter).

VirtualPosition/VirtualTrade add two fields the backtest Trade model
does not need for a completed historical run but that a live-tracked
paper position does: mae_pct and mfe_pct (Maximum Adverse/Favorable
Excursion), the worst and best unrealized % moves seen while the
position was open, updated daily from each session's own low/high --
not just its close.
"""
from dataclasses import dataclass, field
from datetime import date
from typing import Dict, List, Optional, Tuple


@dataclass
class RecommendationRecord:
    """One row per candidate a single engine's .select() call surfaced
    on a single day -- logged whether or not it became a position, so
    "how many recommendations did V1/V2 make today" and "how many
    became trades" are both answerable. Resolution fields (outcome
    onward) start empty and are filled in by the engine once the
    matching VirtualTrade closes (or, for the ones that never opened,
    left as their terminal status)."""
    rec_id: str                    # f"{engine}:{symbol}:{as_of.isoformat()}"
    date: date
    engine: str                    # "V1" | "V2"
    symbol: str
    regime: str
    sector: str
    entry: float
    stop: float
    target_1: float
    target_2: float
    target_3: float
    confidence: int
    risk_reward: float
    capital_at_risk: float
    expected_holding_period_days: Tuple[int, int]
    composite_score: float
    rank: int
    status: str                    # PENDING_FILL | OPENED | MISSED_FILL | REJECTED_CAPACITY | REJECTED_CASH | CLOSED
    # --- resolution fields, populated once/if the position closes ---
    outcome: Optional[str] = None       # "WIN" | "LOSS" | None (still open / never opened)
    mae_pct: Optional[float] = None
    mfe_pct: Optional[float] = None
    holding_days: Optional[int] = None
    exit_reason: Optional[str] = None
    exit_date: Optional[date] = None
    exit_price: Optional[float] = None
    net_pnl: Optional[float] = None


@dataclass
class VirtualPosition:
    """An open (not yet closed) paper position. Mirrors
    src.backtest.engine._OpenPosition's fields (same execution/cost/
    trailing-stop model, so paper-trading results are methodologically
    comparable to the M4.7/M4.8 backtest), plus rec_id (links back to
    the RecommendationRecord that opened it) and the MAE/MFE tracking
    fields a completed backtest Trade never needed."""
    rec_id: str
    engine: str
    symbol: str
    entry_date: date
    entry_price: float
    shares: int
    initial_stop: float
    effective_stop: float
    target_1: float
    target_2: float
    target_3: float
    planned_risk_reward: float
    sector: str
    regime_at_entry: str
    composite_score_at_entry: float
    confidence_at_entry: int
    capital_at_risk: float
    entry_costs: float
    entry_gap_pct: float
    partial_fill: bool
    dimension_scores_at_entry: Dict[str, float] = field(default_factory=dict)
    highest_close_since_entry: float = 0.0
    lowest_low_since_entry: float = 0.0
    highest_high_since_entry: float = 0.0


@dataclass
class VirtualTrade:
    """A closed paper trade -- field-for-field compatible with
    src.backtest.models.Trade (see promotion_criteria.to_backtest_trade)
    with mae_pct/mfe_pct added."""
    rec_id: str
    engine: str
    symbol: str
    entry_date: date
    entry_price: float
    exit_date: date
    exit_price: float
    shares: int
    exit_reason: str
    stop_loss_initial: float
    target_1: float
    target_2: float
    target_3: float
    planned_risk_reward: float
    gross_pnl: float
    entry_costs: float
    exit_costs: float
    net_pnl: float
    net_pnl_pct_of_allocation: float
    holding_days: int
    sector: str
    regime_at_entry: str
    composite_score_at_entry: float
    confidence_at_entry: int
    capital_at_risk: float
    partial_fill: bool
    entry_gap_pct: float
    mae_pct: float
    mfe_pct: float
    dimension_scores_at_entry: Dict[str, float] = field(default_factory=dict)

    @property
    def is_win(self) -> bool:
        return self.net_pnl > 0


@dataclass
class PaperEquityPoint:
    as_of: date
    equity: float
    cash: float
    positions_value: float
    open_positions: int
    regime: str


@dataclass
class PortfolioState:
    """Everything one engine's paper-trading run needs to resume
    across separate daily process invocations -- deliberately a plain,
    fully-serializable structure (see serialization.py), mirroring
    src.backtest.engine.BacktestEngine's own "all mutable state lives
    in self.state" design note, which was written anticipating exactly
    this reuse."""
    engine: str
    cash: float
    open_positions: Dict[str, VirtualPosition] = field(default_factory=dict)
    pending_entries: List[dict] = field(default_factory=list)
    equity_curve: List[PaperEquityPoint] = field(default_factory=list)
    processed_dates: List[str] = field(default_factory=list)   # ISO date strings, for idempotency
    bootstrapped_through: Optional[str] = None                  # ISO date string
