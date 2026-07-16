#!/usr/bin/env python3
"""One-time migration (M1): deduplicate daily_ohlcv and add the missing
(symbol, date) unique constraint, then create every new M1 table.

Why this exists: the Phase 1 audit found src/data/data_ingestion.py
used session.merge() on a record with no primary key set, which
SQLAlchemy silently treats as an INSERT rather than an UPSERT. Running
ingestion multiple times therefore kept adding duplicate rows instead
of replacing them. A direct query against the live database (M1) found
most (symbol, date) pairs had 4 copies -- 81,828 rows where at most
~25,000 (50 symbols x 500 days) should exist. This corrupted every
rolling/EMA/ADX calculation computed on top of it, since those
calculations assume one row per trading day.

This script is idempotent: running it again after it has already run
is a no-op (there will be nothing left to deduplicate, and the schema
already has the constraint).

Usage: python scripts/migrate_dedupe_ohlcv.py
"""
import sys
from pathlib import Path
sys.path.insert(0, str(Path(__file__).parent.parent))

import sqlite3
from config.settings import DB_CONFIG
from src.utils.database_models import init_database
from src.utils.logger import get_logger

logger = get_logger("migrate_dedupe_ohlcv")


def main():
    db_path = DB_CONFIG["connection_string"].replace("sqlite:///", "")
    con = sqlite3.connect(db_path)
    cur = con.cursor()

    cur.execute("SELECT name FROM sqlite_master WHERE type='table' AND name='daily_ohlcv'")
    if not cur.fetchone():
        logger.info("daily_ohlcv does not exist yet -- nothing to migrate, just creating schema.")
        con.close()
        init_database()
        return

    cur.execute("SELECT COUNT(*) FROM daily_ohlcv")
    before = cur.fetchone()[0]

    cur.execute("""
        SELECT COUNT(*) FROM (
            SELECT symbol, date FROM daily_ohlcv GROUP BY symbol, date HAVING COUNT(*) > 1
        )
    """)
    dup_groups = cur.fetchone()[0]
    logger.info(f"daily_ohlcv before migration: {before} rows, {dup_groups} (symbol,date) groups with duplicates")

    # Keep the highest-id row (most recently inserted) per (symbol, date).
    cur.execute("""
        CREATE TABLE daily_ohlcv_deduped AS
        SELECT * FROM daily_ohlcv
        WHERE id IN (
            SELECT MAX(id) FROM daily_ohlcv GROUP BY symbol, date
        )
    """)
    cur.execute("DROP TABLE daily_ohlcv")
    cur.execute("ALTER TABLE daily_ohlcv_deduped RENAME TO daily_ohlcv")
    cur.execute("CREATE UNIQUE INDEX IF NOT EXISTS uq_daily_ohlcv_symbol_date ON daily_ohlcv(symbol, date)")
    cur.execute("CREATE INDEX IF NOT EXISTS ix_daily_ohlcv_symbol ON daily_ohlcv(symbol)")
    cur.execute("CREATE INDEX IF NOT EXISTS ix_daily_ohlcv_date ON daily_ohlcv(date)")
    con.commit()

    cur.execute("SELECT COUNT(*) FROM daily_ohlcv")
    after = cur.fetchone()[0]
    logger.info(f"daily_ohlcv after migration: {after} rows ({before - after} duplicate rows removed)")
    con.close()

    # Create every new M1 table (index_ohlcv, corporate_actions,
    # delivery_data, market_breadth, fii_dii_activity,
    # data_quality_issues) -- create_all() only adds missing tables,
    # it does not touch daily_ohlcv now that it already exists.
    init_database()
    logger.info("New M1 tables created (or already existed).")


if __name__ == "__main__":
    main()
