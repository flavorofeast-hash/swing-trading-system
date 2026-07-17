from datetime import date
from pathlib import Path

from src.paper_trading.models import PaperEquityPoint, PortfolioState, RecommendationRecord, VirtualPosition
from src.paper_trading.serialization import (
    append_recommendations, load_all_recommendations, load_portfolio_state, portfolio_state_from_dict,
    portfolio_state_to_dict, rewrite_recommendations, save_portfolio_state,
)


def _sample_recommendation():
    return RecommendationRecord(
        rec_id="V1:AAA:2026-01-01", date=date(2026, 1, 1), engine="V1", symbol="AAA", regime="BULL",
        sector="IT", entry=100.0, stop=90.0, target_1=110.0, target_2=120.0, target_3=130.0,
        confidence=75, risk_reward=2.0, capital_at_risk=100.0, expected_holding_period_days=(5, 15),
        composite_score=80.0, rank=1, status="PENDING_FILL",
    )


def _sample_position():
    return VirtualPosition(
        rec_id="V1:AAA:2026-01-01", engine="V1", symbol="AAA", entry_date=date(2026, 1, 2), entry_price=101.0,
        shares=10, initial_stop=90.0, effective_stop=90.0, target_1=110.0, target_2=120.0, target_3=130.0,
        planned_risk_reward=2.0, sector="IT", regime_at_entry="BULL", composite_score_at_entry=80.0,
        confidence_at_entry=75, capital_at_risk=100.0, entry_costs=5.0, entry_gap_pct=0.5, partial_fill=False,
        highest_close_since_entry=101.0, lowest_low_since_entry=101.0, highest_high_since_entry=101.0,
    )


def test_portfolio_state_round_trips_through_dict():
    state = PortfolioState(engine="V1", cash=999_000.0, open_positions={"AAA": _sample_position()},
                            equity_curve=[PaperEquityPoint(as_of=date(2026, 1, 2), equity=1_000_000.0, cash=999_000.0,
                                                            positions_value=1010.0, open_positions=1, regime="BULL")],
                            processed_dates=["2026-01-01", "2026-01-02"])
    d = portfolio_state_to_dict(state)
    restored = portfolio_state_from_dict(d)
    assert restored.cash == state.cash
    assert restored.open_positions["AAA"].entry_date == date(2026, 1, 2)
    assert restored.equity_curve[0].as_of == date(2026, 1, 2)
    assert restored.processed_dates == state.processed_dates


def test_portfolio_state_save_and_load_from_disk(tmp_path: Path):
    path = tmp_path / "portfolio_state.json"
    state = PortfolioState(engine="V2", cash=1_000_000.0)
    save_portfolio_state(state, path)
    loaded = load_portfolio_state(path)
    assert loaded is not None
    assert loaded.engine == "V2"
    assert loaded.cash == 1_000_000.0


def test_load_portfolio_state_missing_file_returns_none(tmp_path: Path):
    assert load_portfolio_state(tmp_path / "nope.json") is None


def test_recommendations_log_append_and_reload(tmp_path: Path):
    path = tmp_path / "recs.jsonl"
    r1 = _sample_recommendation()
    append_recommendations([r1], path)
    loaded = load_all_recommendations(path)
    assert len(loaded) == 1
    assert loaded[0].rec_id == r1.rec_id
    assert loaded[0].expected_holding_period_days == (5, 15)


def test_recommendations_log_rewrite_updates_status(tmp_path: Path):
    path = tmp_path / "recs.jsonl"
    r1 = _sample_recommendation()
    append_recommendations([r1], path)
    loaded = load_all_recommendations(path)
    loaded[0].status = "OPENED"
    rewrite_recommendations(loaded, path)
    reloaded = load_all_recommendations(path)
    assert len(reloaded) == 1
    assert reloaded[0].status == "OPENED"
