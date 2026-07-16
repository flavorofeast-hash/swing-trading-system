"""M1 schema tests: the new tables exist and enforce the constraints
that fix the audit's duplicate-data finding."""
from datetime import date


def _fresh_db(monkeypatch, tmp_path):
    import config.settings as settings
    test_db = tmp_path / "schema_test.db"
    monkeypatch.setitem(settings.DB_CONFIG, "connection_string", f"sqlite:///{test_db}")
    from src.utils.database_models import init_database
    return init_database()


def test_all_m1_tables_exist(monkeypatch, tmp_path):
    engine = _fresh_db(monkeypatch, tmp_path)
    from sqlalchemy import inspect
    tables = inspect(engine).get_table_names()
    for expected in ["index_ohlcv", "corporate_actions", "delivery_data",
                      "market_breadth", "fii_dii_activity", "data_quality_issues"]:
        assert expected in tables


def test_daily_ohlcv_rejects_duplicate_symbol_date(monkeypatch, tmp_path):
    _fresh_db(monkeypatch, tmp_path)
    from src.utils.database_models import get_session, DailyOHLCV
    from sqlalchemy.exc import IntegrityError

    session = get_session()
    try:
        session.add(DailyOHLCV(symbol="TCS", date=date(2025, 1, 2), open=100, high=101, low=99, close=100.5, volume=1000))
        session.commit()
        session.add(DailyOHLCV(symbol="TCS", date=date(2025, 1, 2), open=200, high=201, low=199, close=200.5, volume=2000))
        try:
            session.commit()
            raised = False
        except IntegrityError:
            session.rollback()
            raised = True
        assert raised, "the unique constraint on (symbol, date) should reject a raw duplicate insert"
    finally:
        session.close()


def test_index_ohlcv_rejects_duplicate_index_date(monkeypatch, tmp_path):
    _fresh_db(monkeypatch, tmp_path)
    from src.utils.database_models import get_session, IndexOHLCV
    from sqlalchemy.exc import IntegrityError

    session = get_session()
    try:
        session.add(IndexOHLCV(index_name="NIFTY50", date=date(2025, 1, 2), open=100, high=101, low=99, close=100.5))
        session.commit()
        session.add(IndexOHLCV(index_name="NIFTY50", date=date(2025, 1, 2), open=200, high=201, low=199, close=200.5))
        try:
            session.commit()
            raised = False
        except IntegrityError:
            session.rollback()
            raised = True
        assert raised
    finally:
        session.close()
