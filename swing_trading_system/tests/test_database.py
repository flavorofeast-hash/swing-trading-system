"""M0 foundations: database models and session creation still work
after the config/credential changes."""
import tempfile
from pathlib import Path


def test_init_database_creates_tables(monkeypatch, tmp_path):
    # Point DB_CONFIG at a throwaway sqlite file for this test only.
    import config.settings as settings
    test_db = tmp_path / "test_trading_system.db"
    monkeypatch.setitem(settings.DB_CONFIG, "connection_string", f"sqlite:///{test_db}")

    import src.utils.database_models as models

    engine = models.init_database()
    from sqlalchemy import inspect
    tables = inspect(engine).get_table_names()
    for expected in ["daily_ohlcv", "technical_indicators", "trades", "portfolio_snapshots", "watchlists"]:
        assert expected in tables


def test_get_session_returns_working_session(monkeypatch, tmp_path):
    import config.settings as settings
    test_db = tmp_path / "test_trading_system2.db"
    monkeypatch.setitem(settings.DB_CONFIG, "connection_string", f"sqlite:///{test_db}")

    import src.utils.database_models as models
    models.init_database()

    session = models.get_session()
    try:
        count = session.query(models.DailyOHLCV).count()
        assert count == 0
    finally:
        session.close()
