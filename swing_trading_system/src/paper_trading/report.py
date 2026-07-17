"""Assembles the data behind one day's paper-trading report: V1
recommendations, V2 recommendations, which symbols both engines
recommended (shared) vs. only one did (unique), both virtual
portfolios' current snapshot, and the promotion-criteria dashboard.
Pure data assembly -- src/paper_trading/render_html.py turns the
dict this produces into the actual report document.
"""
from dataclasses import asdict
from datetime import date
from typing import Dict, List

from src.paper_trading.engine import PaperTradingEngine
from src.paper_trading.models import RecommendationRecord
from src.paper_trading.promotion_criteria import evaluate_promotion_criteria, performance_metrics


def _recs_for_date(recs: List[RecommendationRecord], as_of: date) -> List[RecommendationRecord]:
    return [r for r in recs if r.date == as_of]


def build_daily_report_data(v1_engine: PaperTradingEngine, v2_engine: PaperTradingEngine, as_of: date) -> Dict:
    v1_recs_all = v1_engine.load_recommendations()
    v2_recs_all = v2_engine.load_recommendations()
    v1_today = _recs_for_date(v1_recs_all, as_of)
    v2_today = _recs_for_date(v2_recs_all, as_of)

    v1_symbols = {r.symbol for r in v1_today}
    v2_symbols = {r.symbol for r in v2_today}
    shared_symbols = sorted(v1_symbols & v2_symbols)
    v1_unique = sorted(v1_symbols - v2_symbols)
    v2_unique = sorted(v2_symbols - v1_symbols)

    v1_trades = v1_engine.load_trades()
    v2_trades = v2_engine.load_trades()

    v1_state = v1_engine.state
    v2_state = v2_engine.state
    v1_equity_today = next((e for e in v1_state.equity_curve if e.as_of == as_of), None)
    v2_equity_today = next((e for e in v2_state.equity_curve if e.as_of == as_of), None)

    v1_metrics = performance_metrics(v1_trades, v1_state.equity_curve, v1_engine.capital) if v1_trades else None
    v2_metrics = performance_metrics(v2_trades, v2_state.equity_curve, v2_engine.capital) if v2_trades else None

    promotion = evaluate_promotion_criteria(v1_trades, v2_trades)

    return {
        "as_of": as_of,
        "v1_recommendations_today": v1_today,
        "v2_recommendations_today": v2_today,
        "shared_symbols": shared_symbols,
        "v1_unique_symbols": v1_unique,
        "v2_unique_symbols": v2_unique,
        "v1_portfolio": {
            "cash": v1_state.cash, "open_positions": list(v1_state.open_positions.values()),
            "equity_today": v1_equity_today, "capital": v1_engine.capital,
            "closed_trades_count": len(v1_trades),
        },
        "v2_portfolio": {
            "cash": v2_state.cash, "open_positions": list(v2_state.open_positions.values()),
            "equity_today": v2_equity_today, "capital": v2_engine.capital,
            "closed_trades_count": len(v2_trades),
        },
        "v1_metrics": v1_metrics,
        "v2_metrics": v2_metrics,
        "promotion": promotion,
    }
