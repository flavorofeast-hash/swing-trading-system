"""Output data structures for the Stock Selection Engine.

Reuses src.regime.models.DimensionScore for per-dimension scores --
selection depending on regime is the intended direction (Stock
Selection must obey the Regime Engine), so this is not a circular
dependency; regime.models has no knowledge of selection.
"""
from dataclasses import dataclass, field
from datetime import date
from typing import Dict, List, Optional, Tuple

from src.regime.models import DimensionScore


@dataclass
class RiskLevels:
    """Every number the Risk Engine independently computes for one
    candidate. Targets are derived from structural resistance levels,
    never as a fixed multiple of the stop distance -- see
    src/selection/config.py's comment on TARGET_WINDOWS_DAYS for why
    that specific shortcut is the bug this project must never repeat."""
    entry: float
    initial_stop: float
    trailing_stop_rule: str          # human-readable description of the ongoing rule, not a fixed price
    target_1: float
    target_2: float
    target_3: float
    risk_pct: float                  # (entry - initial_stop) / entry * 100
    expected_reward_pct: float       # blended across targets per TARGET_EXIT_WEIGHTS
    risk_reward_ratio: float         # expected_reward_pct / risk_pct -- a genuine output, not assumed
    position_size_shares: int
    position_size_value: float
    capital_at_risk: float           # position_size_shares * (entry - initial_stop)


@dataclass
class RejectedStock:
    symbol: str
    stage: str              # which pipeline stage rejected it
    reason: str             # short machine-checkable category, e.g. "Weak Trend"
    detail: str = ""        # human-readable specifics


@dataclass
class TradeRecommendation:
    """A single, fully-explainable stock recommendation. Every field
    required by the M3 explainability mandate (why selected, why now,
    why this sector, why this risk, why this target, why this stop,
    expected holding period, confidence) is present here or derivable
    from .explain()."""
    symbol: str
    as_of: date
    rank: int
    composite_score: float
    confidence: int
    sector: str
    regime: str
    dimension_scores: Dict[str, DimensionScore]
    risk: RiskLevels
    entry_confirmations: Dict[str, bool]
    expected_holding_period_days: Tuple[int, int]   # (min, max) -- swing-trade window, not a promise
    reasons: List[str] = field(default_factory=list)
    warnings: List[str] = field(default_factory=list)

    def explain(self) -> str:
        conf_pass = sum(1 for v in self.entry_confirmations.values() if v)
        conf_total = len(self.entry_confirmations)
        lines = [
            f"#{self.rank} {self.symbol} -- score {self.composite_score:.1f}/100, "
            f"confidence {self.confidence}/100 (sector: {self.sector}, regime: {self.regime})",
            f"Entry: {self.risk.entry:.2f} | Stop: {self.risk.initial_stop:.2f} "
            f"({self.risk.risk_pct:.1f}% risk) | Targets: {self.risk.target_1:.2f} / "
            f"{self.risk.target_2:.2f} / {self.risk.target_3:.2f} | "
            f"R:R {self.risk.risk_reward_ratio:.2f} | Trailing: {self.risk.trailing_stop_rule}",
            f"Position size: {self.risk.position_size_shares} shares "
            f"(Rs.{self.risk.position_size_value:,.0f}, capital at risk Rs.{self.risk.capital_at_risk:,.0f})",
            f"Entry confirmations: {conf_pass}/{conf_total} "
            f"({', '.join(k for k, v in self.entry_confirmations.items() if v)})",
            f"Expected holding period: {self.expected_holding_period_days[0]}-"
            f"{self.expected_holding_period_days[1]} sessions",
        ]
        if self.reasons:
            lines.append("Why: " + "; ".join(self.reasons))
        if self.warnings:
            lines.append("Warnings: " + "; ".join(self.warnings))
        return "\n".join(lines)


@dataclass
class SelectionOutput:
    """Everything one call to StockSelectionEngine.select() produces
    for one as_of date."""
    as_of: date
    regime: str
    universe_name: str
    universe_size: int
    recommendations: List[TradeRecommendation] = field(default_factory=list)
    rejected: List[RejectedStock] = field(default_factory=list)
    warnings: List[str] = field(default_factory=list)

    def summary(self) -> str:
        lines = [f"{self.as_of}: {len(self.recommendations)} recommendation(s) from a universe of "
                 f"{self.universe_size} ({self.universe_name}), regime={self.regime}, "
                 f"{len(self.rejected)} rejected"]
        for rec in self.recommendations:
            lines.append(rec.explain())
        return "\n\n".join(lines)

    def rejection_reasons_summary(self) -> Dict[str, int]:
        counts: Dict[str, int] = {}
        for r in self.rejected:
            counts[r.reason] = counts.get(r.reason, 0) + 1
        return counts
