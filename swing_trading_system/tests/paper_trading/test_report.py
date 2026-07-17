from pathlib import Path

from src.paper_trading.engine import PaperTradingEngine
from src.paper_trading.report import build_daily_report_data
from tests.paper_trading.fakes import D0, D1, D2, FakeDataFeed, StubRegimeEngine, StubSectorEngine, StubSelectionEngine, make_recommendation


def _engine(tmp_path, engine_version, schedule):
    engine = PaperTradingEngine(engine_version, state_dir=tmp_path / engine_version, data_feed=FakeDataFeed())
    engine.regime_engine = StubRegimeEngine()
    engine.sector_engine = StubSectorEngine()
    engine.selection_engine = StubSelectionEngine(schedule)
    return engine


def test_shared_and_unique_recommendation_detection(tmp_path: Path):
    v1 = _engine(tmp_path, "V1", {D1: [make_recommendation(D1, symbol="AAA")]})
    v2 = _engine(tmp_path, "V2", {D1: [make_recommendation(D1, symbol="AAA")]})
    v1.process_day(D0); v1.process_day(D1)
    v2.process_day(D0); v2.process_day(D1)

    data = build_daily_report_data(v1, v2, D1)
    assert data["shared_symbols"] == ["AAA"]
    assert data["v1_unique_symbols"] == []
    assert data["v2_unique_symbols"] == []


def test_unique_recommendations_when_engines_diverge(tmp_path: Path):
    v1 = _engine(tmp_path, "V1", {D1: [make_recommendation(D1, symbol="AAA")]})
    v2 = _engine(tmp_path, "V2", {D1: [make_recommendation(D1, symbol="ZZZ")]})
    v1.feed.universe_symbols = ["AAA", "ZZZ"]
    v2.feed.universe_symbols = ["AAA", "ZZZ"]
    v1.process_day(D0); v1.process_day(D1)
    v2.process_day(D0); v2.process_day(D1)

    data = build_daily_report_data(v1, v2, D1)
    assert data["shared_symbols"] == []
    assert data["v1_unique_symbols"] == ["AAA"]
    assert data["v2_unique_symbols"] == ["ZZZ"]


def test_report_data_includes_portfolio_snapshot(tmp_path: Path):
    v1 = _engine(tmp_path, "V1", {})
    v2 = _engine(tmp_path, "V2", {})
    v1.process_day(D0)
    v2.process_day(D0)
    data = build_daily_report_data(v1, v2, D0)
    assert data["v1_portfolio"]["cash"] == v1.capital
    assert data["v2_portfolio"]["cash"] == v2.capital
    assert data["v1_metrics"] is None   # no closed trades yet
    assert data["promotion"]["stage"].startswith("INSUFFICIENT")
