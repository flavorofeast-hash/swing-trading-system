from typing import Dict, List

class TradeReviewAI:
    def review(self, trade: Dict, history: List[Dict]) -> Dict:
        mistakes = []
        if trade.get("risk_percent", 0) > 2:
            mistakes.append("Oversized position")
        if trade.get("risk_reward", 2) < 1.5:
            mistakes.append("Poor R:R ratio")
        if trade.get("emotion_score", 5) < 4:
            mistakes.append("Stress trading detected")

        recommendations = []
        for m in mistakes:
            if "Oversized" in m: recommendations.append("Stick to 1% risk rule")
            elif "R:R" in m: recommendations.append("Wait for 2:1 minimum R:R")
            elif "Stress" in m: recommendations.append("Take a break after losses")

        pnl = trade.get("pnl", 0)
        grade = "A" if pnl > 0 and not mistakes else "B" if pnl > 0 else "C"

        return {
            "grade": grade, "mistakes": mistakes,
            "recommendations": recommendations if recommendations else ["Good execution"],
        }
