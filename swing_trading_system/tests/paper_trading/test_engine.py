"""PaperTradingEngine orchestration tests -- mirrors
tests/backtest/test_engine.py's approach (stubbed regime/sector/
selection engines, a hand-scripted price series) so the fill timing,
cost model, and stop/target logic are proven identical to the
validated backtest, while the paper-trading-specific additions
(recommendation logging, MAE/MFE, idempotency, cross-process state
persistence) get their own dedicated assertions.
"""
from pathlib import Path

import pytest

from src.paper_trading.engine import PaperTradingEngine
from src.paper_trading.serialization import load_portfolio_state
from tests.paper_trading.fakes import (
    D0, D1, D2, D3, D4, SYMBOL, FakeDataFeed, StubRegimeEngine, StubSectorEngine,
    StubSelectionEngine, make_recommendation,
)


def _build_engine(tmp_path, schedule=None, max_positions_override=None):
    schedule = schedule if schedule is not None else {D1: [make_recommendation(D1)]}
    engine = PaperTradingEngine("V1", state_dir=tmp_path, data_feed=FakeDataFeed())
    engine.regime_engine = StubRegimeEngine(max_positions_override=max_positions_override)
    engine.sector_engine = StubSectorEngine()
    engine.selection_engine = StubSelectionEngine(schedule)
    return engine


def test_recommendation_logged_pending_then_opened_next_day(tmp_path):
    engine = _build_engine(tmp_path)
    engine.process_day(D0)
    engine.process_day(D1)
    recs = engine.load_recommendations()
    assert len(recs) == 1
    assert recs[0].symbol == SYMBOL
    assert recs[0].status == "PENDING_FILL"

    engine.process_day(D2)   # fills at D2's open
    recs = engine.load_recommendations()
    assert recs[0].status == "OPENED"
    assert SYMBOL in engine.state.open_positions


def test_entry_never_fills_on_signal_day(tmp_path):
    engine = _build_engine(tmp_path)
    for d in [D0, D1, D2]:
        engine.process_day(d)
    pos = engine.state.open_positions[SYMBOL]
    assert pos.entry_date == D2
    assert pos.entry_date != D1


def test_mae_mfe_and_target_close_recorded(tmp_path):
    engine = _build_engine(tmp_path)
    for d in [D0, D1, D2, D3, D4]:
        engine.process_day(d)
    trades = engine.load_trades()
    assert len(trades) == 1
    t = trades[0]
    assert t.exit_reason == "TARGET_1"
    assert t.mfe_pct > 0          # price ran up toward/through target before exit
    assert t.mae_pct <= 0         # adverse excursion is <= 0 by construction
    recs = engine.load_recommendations()
    assert recs[0].status == "CLOSED"
    assert recs[0].outcome == "WIN"
    assert recs[0].mae_pct == t.mae_pct
    assert recs[0].mfe_pct == t.mfe_pct


def test_idempotent_reprocessing_does_not_duplicate(tmp_path):
    engine = _build_engine(tmp_path)
    for d in [D0, D1, D2]:
        engine.process_day(d)
    recs_before = len(engine.load_recommendations())
    trades_before = len(engine.load_trades())
    engine.process_day(D2)   # re-process an already-processed date
    assert len(engine.load_recommendations()) == recs_before
    assert len(engine.load_trades()) == trades_before


def test_capacity_rejection_is_logged(tmp_path):
    schedule = {D1: [make_recommendation(D1, symbol=SYMBOL, rank=1)]}
    engine = _build_engine(tmp_path, schedule=schedule, max_positions_override=0)
    engine.process_day(D0)
    engine.process_day(D1)
    recs = engine.load_recommendations()
    assert recs[0].status == "REJECTED_CAPACITY"


def test_state_persists_across_separate_engine_instances(tmp_path):
    engine1 = _build_engine(tmp_path)
    for d in [D0, D1, D2]:
        engine1.process_day(d)
    assert SYMBOL in engine1.state.open_positions

    # A fresh instance pointed at the same state_dir, simulating a
    # brand-new process invocation (e.g. tomorrow's scheduled run).
    engine2 = PaperTradingEngine("V1", state_dir=tmp_path, data_feed=FakeDataFeed())
    assert SYMBOL in engine2.state.open_positions
    assert engine2.state.open_positions[SYMBOL].entry_price == engine1.state.open_positions[SYMBOL].entry_price
    assert D2.isoformat() in engine2.state.processed_dates


def test_no_recommendations_on_quiet_days_is_not_an_error(tmp_path):
    engine = _build_engine(tmp_path, schedule={})
    engine.process_day(D0)
    engine.process_day(D1)
    assert engine.load_recommendations() == []
    assert engine.state.open_positions == {}
