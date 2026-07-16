import sys
from pathlib import Path
sys.path.insert(0, str(Path(__file__).parent.parent.parent))
from typing import Dict
from config.settings import POSITION_SIZING, VIX_REGIMES, DRAWDOWN_CONFIG, PORTFOLIO_LIMITS
from src.utils.logger import get_logger

logger = get_logger("position_sizing")

class PositionSizer:
    def __init__(self, total_capital: float = 500000):
        self.total_capital = total_capital
        self.current_capital = total_capital
        self.peak_capital = total_capital
        self.open_positions = []
        self.portfolio_heat = 0.0

    def calculate(self, symbol: str, entry: float, stop: float, vix: float = 20,
                  setup_score: int = 80, drawdown: float = 0) -> Dict:
        risk_pct = self._get_risk_percent(vix, setup_score, drawdown)
        risk_amount = self.current_capital * (risk_pct / 100)
        risk_per_share = abs(entry - stop)
        if risk_per_share <= 0:
            return {"valid": False, "reason": "Invalid stop"}
        shares = int(risk_amount / risk_per_share)
        position_size = shares * entry

        max_pos = self.current_capital * (POSITION_SIZING["max_position_size_percent"] / 100)
        if position_size > max_pos:
            shares = int(max_pos / entry)
            position_size = shares * entry

        projected_heat = self.portfolio_heat + risk_pct
        if projected_heat > PORTFOLIO_LIMITS["max_portfolio_heat_percent"]:
            return {"valid": False, "reason": "Heat limit exceeded"}

        if len(self.open_positions) >= PORTFOLIO_LIMITS["max_open_positions"]:
            return {"valid": False, "reason": "Max positions reached"}

        return {
            "valid": True, "symbol": symbol, "shares": shares,
            "position_size": position_size, "risk_amount": risk_amount,
            "risk_percent": risk_pct, "entry": entry, "stop": stop,
        }

    def _get_risk_percent(self, vix, setup_score, drawdown):
        base = POSITION_SIZING["base_risk_percent"]
        for regime, cfg in VIX_REGIMES.items():
            if vix <= cfg["max_vix"]:
                base = cfg["risk_percent"]
                break
        if setup_score >= 90: base *= 1.5
        elif setup_score >= 85: base *= 1.2
        elif setup_score < 70: base *= 0.8
        if drawdown >= DRAWDOWN_CONFIG["audit_threshold"]: base *= 0.25
        elif drawdown >= DRAWDOWN_CONFIG["halt_threshold"]: base *= 0.5
        elif drawdown >= DRAWDOWN_CONFIG["alert_threshold"]: base *= 0.75
        elif drawdown >= DRAWDOWN_CONFIG["warning_threshold"]: base *= 0.9
        return min(base, POSITION_SIZING["base_risk_percent"] * 1.5)
