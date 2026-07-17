"""JSON (de)serialization for the paper trading state model. Kept
separate from models.py and engine.py so the "how do dataclasses with
date fields survive a JSON round-trip" concern lives in exactly one
place, not scattered through the engine's day-loop.
"""
import json
from dataclasses import asdict
from datetime import date
from pathlib import Path
from typing import List, Optional

from src.paper_trading.models import (
    PaperEquityPoint, PortfolioState, RecommendationRecord, VirtualPosition, VirtualTrade,
)


def _date_to_str(d):
    return d.isoformat() if isinstance(d, date) else d


def _str_to_date(s):
    return date.fromisoformat(s) if isinstance(s, str) else s


def _rec_to_dict(r: RecommendationRecord) -> dict:
    d = asdict(r)
    d["date"] = _date_to_str(r.date)
    d["exit_date"] = _date_to_str(r.exit_date)
    return d


def _rec_from_dict(d: dict) -> RecommendationRecord:
    d = dict(d)
    d["date"] = _str_to_date(d["date"])
    d["exit_date"] = _str_to_date(d.get("exit_date"))
    d["expected_holding_period_days"] = tuple(d["expected_holding_period_days"])
    return RecommendationRecord(**d)


def _position_to_dict(p: VirtualPosition) -> dict:
    d = asdict(p)
    d["entry_date"] = _date_to_str(p.entry_date)
    return d


def _position_from_dict(d: dict) -> VirtualPosition:
    d = dict(d)
    d["entry_date"] = _str_to_date(d["entry_date"])
    return VirtualPosition(**d)


def _trade_to_dict(t: VirtualTrade) -> dict:
    d = asdict(t)
    d["entry_date"] = _date_to_str(t.entry_date)
    d["exit_date"] = _date_to_str(t.exit_date)
    return d


def _trade_from_dict(d: dict) -> VirtualTrade:
    d = dict(d)
    d["entry_date"] = _str_to_date(d["entry_date"])
    d["exit_date"] = _str_to_date(d["exit_date"])
    return VirtualTrade(**d)


def _equity_point_to_dict(e: PaperEquityPoint) -> dict:
    d = asdict(e)
    d["as_of"] = _date_to_str(e.as_of)
    return d


def _equity_point_from_dict(d: dict) -> PaperEquityPoint:
    d = dict(d)
    d["as_of"] = _str_to_date(d["as_of"])
    return PaperEquityPoint(**d)


def portfolio_state_to_dict(state: PortfolioState) -> dict:
    return {
        "engine": state.engine,
        "cash": state.cash,
        "open_positions": {sym: _position_to_dict(p) for sym, p in state.open_positions.items()},
        "pending_entries": state.pending_entries,
        "equity_curve": [_equity_point_to_dict(e) for e in state.equity_curve],
        "processed_dates": state.processed_dates,
        "bootstrapped_through": state.bootstrapped_through,
    }


def portfolio_state_from_dict(d: dict) -> PortfolioState:
    return PortfolioState(
        engine=d["engine"], cash=d["cash"],
        open_positions={sym: _position_from_dict(p) for sym, p in d.get("open_positions", {}).items()},
        pending_entries=d.get("pending_entries", []),
        equity_curve=[_equity_point_from_dict(e) for e in d.get("equity_curve", [])],
        processed_dates=d.get("processed_dates", []),
        bootstrapped_through=d.get("bootstrapped_through"),
    )


def save_portfolio_state(state: PortfolioState, path: Path) -> None:
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_text(json.dumps(portfolio_state_to_dict(state), indent=2))


def load_portfolio_state(path: Path) -> Optional[PortfolioState]:
    if not path.exists():
        return None
    return portfolio_state_from_dict(json.loads(path.read_text()))


def append_recommendations(records: List[RecommendationRecord], path: Path) -> None:
    path.parent.mkdir(parents=True, exist_ok=True)
    with open(path, "a") as f:
        for r in records:
            f.write(json.dumps(_rec_to_dict(r)) + "\n")


def load_all_recommendations(path: Path) -> List[RecommendationRecord]:
    if not path.exists():
        return []
    out = []
    with open(path) as f:
        for line in f:
            line = line.strip()
            if line:
                out.append(_rec_from_dict(json.loads(line)))
    return out


def rewrite_recommendations(records: List[RecommendationRecord], path: Path) -> None:
    """Used only when a recommendation's resolution fields change
    (a position it spawned closes) -- the log is small enough (one
    engine's daily candidate count, not the full universe) that a full
    rewrite is simpler and safer than an in-place line edit."""
    path.parent.mkdir(parents=True, exist_ok=True)
    with open(path, "w") as f:
        for r in records:
            f.write(json.dumps(_rec_to_dict(r)) + "\n")


def append_trades(trades: List[VirtualTrade], path: Path) -> None:
    path.parent.mkdir(parents=True, exist_ok=True)
    with open(path, "a") as f:
        for t in trades:
            f.write(json.dumps(_trade_to_dict(t)) + "\n")


def load_all_trades(path: Path) -> List[VirtualTrade]:
    if not path.exists():
        return []
    out = []
    with open(path) as f:
        for line in f:
            line = line.strip()
            if line:
                out.append(_trade_from_dict(json.loads(line)))
    return out
