"""Regression test for the Phase 1 audit's duplicate-row finding:
saving the same (symbol, date) twice must update in place, not insert
a second copy. This is the exact bug found in the live database
(81,828 rows where at most ~25,000 should have existed)."""
from datetime import date
import pandas as pd


def _isolated_ingestion(monkeypatch, tmp_path):
    import config.settings as settings
    test_db = tmp_path / "upsert_test.db"
    monkeypatch.setitem(settings.DB_CONFIG, "connection_string", f"sqlite:///{test_db}")
    from src.utils.database_models import init_database
    init_database()
    from src.data.data_ingestion import DataIngestion
    return DataIngestion()


def _df(symbol, d, close):
    return pd.DataFrame({
        "date": [d], "symbol": [symbol], "open": [close - 1], "high": [close + 1],
        "low": [close - 2], "close": [close], "volume": [1000],
    })


def test_saving_the_same_symbol_date_twice_does_not_duplicate(monkeypatch, tmp_path):
    ingestion = _isolated_ingestion(monkeypatch, tmp_path)
    d = date(2025, 1, 2)

    ingestion.save_ohlcv(_df("RELIANCE", d, 100.0))
    ingestion.save_ohlcv(_df("RELIANCE", d, 105.0))  # re-ingest the same day with a revised price

    from src.utils.database_models import get_session, DailyOHLCV
    session = get_session()
    try:
        rows = session.query(DailyOHLCV).filter_by(symbol="RELIANCE", date=d).all()
        assert len(rows) == 1
        assert float(rows[0].close) == 105.0  # the second save wins -- update, not append
    finally:
        session.close()


def test_saving_different_dates_keeps_both_rows(monkeypatch, tmp_path):
    ingestion = _isolated_ingestion(monkeypatch, tmp_path)
    ingestion.save_ohlcv(_df("RELIANCE", date(2025, 1, 2), 100.0))
    ingestion.save_ohlcv(_df("RELIANCE", date(2025, 1, 3), 101.0))

    from src.utils.database_models import get_session, DailyOHLCV
    session = get_session()
    try:
        rows = session.query(DailyOHLCV).filter_by(symbol="RELIANCE").all()
        assert len(rows) == 2
    finally:
        session.close()
