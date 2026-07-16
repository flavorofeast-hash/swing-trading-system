"""Output data structures for the Market Regime Engine."""
from dataclasses import dataclass, field
from datetime import date
from typing import Dict, List, Optional


@dataclass
class DimensionScore:
    """One input dimension's score plus enough detail to explain it."""
    name: str
    score: float               # 0-100, higher = more favorable for new longs
    raw_value: Optional[float] # the underlying number (e.g. VIX=18.3, ADX=22.1)
    available: bool = True     # False if data was missing and this was excluded
    detail: str = ""           # human-readable one-liner for the explainability layer


@dataclass
class RegimeOutput:
    """Everything the rest of the platform is required to consult
    before generating or acting on a signal (M2 mission: no BUY/SELL
    may bypass this)."""
    as_of: date
    regime: str                        # one of config.ALL_REGIMES
    raw_regime: str                     # the pre-hysteresis label, for transparency
    composite_score: float              # 0-100
    confidence: int                     # 0-100
    trading_bias: str
    max_exposure_pct: float
    position_size_multiplier: float
    max_positions: int
    allow_new_buys: bool
    capital_preservation: bool
    reasons: List[str] = field(default_factory=list)      # why this regime, in order of importance
    dimension_scores: Dict[str, DimensionScore] = field(default_factory=dict)
    warnings: List[str] = field(default_factory=list)     # missing data, degraded confidence, etc.

    def explain(self) -> str:
        lines = [f"{self.as_of}: {self.regime} (confidence {self.confidence}/100, score {self.composite_score:.1f}/100)"]
        lines.append(f"Bias: {self.trading_bias} | Max exposure: {self.max_exposure_pct}% | "
                      f"Size x{self.position_size_multiplier} | Max positions: {self.max_positions} | "
                      f"New buys allowed: {self.allow_new_buys} | Capital preservation: {self.capital_preservation}")
        if self.reasons:
            lines.append("Reasons: " + "; ".join(self.reasons))
        if self.warnings:
            lines.append("Warnings: " + "; ".join(self.warnings))
        return "\n".join(lines)
