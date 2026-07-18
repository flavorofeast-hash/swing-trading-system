#!/usr/bin/env python3
"""One-time repair (M6 bug fix): restore daily_ohlcv.id as a genuine
SQLite INTEGER PRIMARY KEY.

Root cause
----------
scripts/migrate_dedupe_ohlcv.py (M1) deduplicated daily_ohlcv using:

    CREATE TABLE daily_ohlcv_deduped AS
    SELECT * FROM daily_ohlcv WHERE id IN (...)

`CREATE TABLE ... AS SELECT` does not preserve the source table's column
constraints -- it declares every column from SQLite's inferred type
affinity only. The rebuilt table ended up with `id INT` and no PRIMARY
KEY clause at all (verified via `sqlite_master`), instead of the
`id INTEGER PRIMARY KEY` the DailyOHLCV model has always correctly
declared (verified by running Base.metadata.create_all() against a
fresh database and diffing the resulting DDL against the live table --
they differ only in this one column).

SQLite only treats a column as an alias for the row's autoincrementing
rowid when it is declared with the exact type "INTEGER" AND is the
table's PRIMARY KEY. "INT" (no PRIMARY KEY) is an ordinary nullable
column. This was silently harmless for single-row commits (SQLAlchemy
falls back to cursor.lastrowid, which happens to return a value even
though it no longer matched what's actually stored in `id`), but the
moment a commit flushes more than one brand-new row at once -- exactly
what src/data/data_ingestion.py's save_ohlcv() does on every real
symbol download -- SQLAlchemy cannot resolve a primary key for the
batch and raises:

    sqlalchemy.orm.exc.FlushError: Instance <DailyOHLCV at ...> has a
    NULL identity key.

This is reproduced and explained in full in the M6 bug report. The
DailyOHLCV model itself (src/utils/database_models.py) is correct and
is NOT modified by this script -- confirmed by the create_all() diff
above. No other table was affected: migrate_dedupe_ohlcv.py's CTAS
rebuild only ever touched daily_ohlcv; every other table was created
fresh via Base.metadata.create_all() and already has a correct
PRIMARY KEY (verified directly against the live database before
writing this script).

What this script does
----------------------
Rebuilds daily_ohlcv with `id` correctly declared as
`INTEGER PRIMARY KEY`, preserving every existing row's `id` value
exactly (all 24,831 existing rows already have a non-NULL, unique id --
this repairs the table's constraint, it does not touch any data) and
every other column's existing declared type verbatim (no other column
is touched -- this is not a schema redesign). The three existing
indexes (the (symbol, date) unique constraint and the two lookup
indexes) are recreated identically. The pre-fix table is kept as
daily_ohlcv_pre_id_fix_backup rather than dropped, so this is
reversible until a maintainer explicitly removes the backup.

Idempotent: if daily_ohlcv.id is already a real PRIMARY KEY, this
script logs that and exits without making any change.

Usage: python scripts/fix_daily_ohlcv_primary_key.py
"""
import sys
from pathlib import Path
sys.path.insert(0, str(Path(__file__).parent.parent))

import sqlite3
from config.settings import DB_CONFIG
from src.utils.logger import get_logger

logger = get_logger("fix_daily_ohlcv_primary_key")


def _table_sql(cur, table):
    cur.execute("SELECT sql FROM sqlite_master WHERE type='table' AND name=?", (table,))
    row = cur.fetchone()
    return row[0] if row else None


def _has_real_primary_key(table_sql: str) -> bool:
    return table_sql is not None and "PRIMARY KEY" in table_sql.upper()


def main():
    db_path = DB_CONFIG["connection_string"].replace("sqlite:///", "")
    con = sqlite3.connect(db_path)
    cur = con.cursor()

    current_sql = _table_sql(cur, "daily_ohlcv")
    if current_sql is None:
        logger.info("daily_ohlcv does not exist -- nothing to repair.")
        con.close()
        return
    if _has_real_primary_key(current_sql):
        logger.info("daily_ohlcv.id is already a real PRIMARY KEY -- no repair needed.")
        con.close()
        return

    logger.info("Confirmed broken schema (no PRIMARY KEY on daily_ohlcv). Current DDL:")
    logger.info(current_sql)

    cur.execute("SELECT COUNT(*) FROM daily_ohlcv")
    before_count = cur.fetchone()[0]
    cur.execute("SELECT COUNT(*) FROM daily_ohlcv WHERE id IS NULL")
    null_id_count = cur.fetchone()[0]
    logger.info(f"daily_ohlcv before repair: {before_count} rows ({null_id_count} with NULL id)")

    # Read every non-id column currently on the live table, in order,
    # so the rebuilt table's non-id columns are declared identically --
    # this repairs only the id column's constraint, nothing else.
    cur.execute("PRAGMA table_info(daily_ohlcv)")
    columns = cur.fetchall()  # (cid, name, type, notnull, dflt_value, pk)
    other_cols_sql = []
    other_col_names = []
    for _, name, coltype, notnull, dflt, pk in columns:
        if name == "id":
            continue
        piece = f'"{name}" {coltype}'
        if dflt is not None:
            piece += f" DEFAULT {dflt}"
        if notnull:
            piece += " NOT NULL"
        other_cols_sql.append(piece)
        other_col_names.append(name)

    create_stmt = (
        'CREATE TABLE "daily_ohlcv_id_fixed" (\n'
        '  id INTEGER PRIMARY KEY,\n'
        + ",\n".join(f"  {c}" for c in other_cols_sql)
        + "\n)"
    )
    logger.info("Rebuilding with corrected DDL:")
    logger.info(create_stmt)

    cur.execute("BEGIN")
    try:
        cur.execute("DROP TABLE IF EXISTS daily_ohlcv_id_fixed")
        cur.execute(create_stmt)

        col_list = ", ".join(['"id"'] + [f'"{c}"' for c in other_col_names])
        cur.execute(
            f'INSERT INTO daily_ohlcv_id_fixed ({col_list}) '
            f'SELECT {col_list} FROM daily_ohlcv'
        )

        cur.execute("ALTER TABLE daily_ohlcv RENAME TO daily_ohlcv_pre_id_fix_backup")
        # SQLite index names are unique database-wide, not per-table --
        # renaming the table above carries its existing indexes along
        # *under their original names*, now pointing at the backup
        # table. Drop them there (the backup is never queried, it does
        # not need indexes) before creating same-named indexes on the
        # rebuilt table below, otherwise a later `CREATE INDEX IF NOT
        # EXISTS ON daily_ohlcv` silently no-ops against the name
        # collision and the live table ends up with no indexes at all
        # -- exactly the bug this comment is here to prevent recurring.
        cur.execute("DROP INDEX IF EXISTS uq_daily_ohlcv_symbol_date")
        cur.execute("DROP INDEX IF EXISTS ix_daily_ohlcv_symbol")
        cur.execute("DROP INDEX IF EXISTS ix_daily_ohlcv_date")

        cur.execute("ALTER TABLE daily_ohlcv_id_fixed RENAME TO daily_ohlcv")

        cur.execute("CREATE UNIQUE INDEX uq_daily_ohlcv_symbol_date ON daily_ohlcv(symbol, date)")
        cur.execute("CREATE INDEX ix_daily_ohlcv_symbol ON daily_ohlcv(symbol)")
        cur.execute("CREATE INDEX ix_daily_ohlcv_date ON daily_ohlcv(date)")

        con.commit()
    except Exception:
        con.rollback()
        logger.error("Repair failed and was rolled back -- daily_ohlcv is unchanged.")
        raise

    cur.execute("SELECT COUNT(*) FROM daily_ohlcv")
    after_count = cur.fetchone()[0]
    cur.execute("SELECT sql FROM sqlite_master WHERE type='table' AND name='daily_ohlcv'")
    new_sql = cur.fetchone()[0]

    logger.info(f"daily_ohlcv after repair: {after_count} rows (before: {before_count})")
    logger.info(f"Row count unchanged: {after_count == before_count}")
    logger.info(f"PRIMARY KEY now present: {_has_real_primary_key(new_sql)}")
    logger.info("Old table preserved as daily_ohlcv_pre_id_fix_backup for verification; not dropped.")
    con.close()


if __name__ == "__main__":
    main()
