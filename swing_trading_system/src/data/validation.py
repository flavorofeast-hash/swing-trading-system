"""Data quality validation for OHLCV data.

Every check here answers one specific question from the M1 objectives:
missing candles, duplicate records, timezone inconsistencies, corporate
action jumps, and generally bad data. Nothing in this module fetches
data or talks to a provider -- it only inspects a DataFrame (or the
database) already produced by the ingestion layer, so it can be run
against synthetic data in tests as easily as against real data.
"""
from datetime import date, timedelta
from typing import List, Dict
import pandas as pd
from src.utils.trading_calendar import trading_days_between
from src.utils.logger import get_logger

logger = get_logger("data_validation")

# A single-day close-to-close move beyond this magnitude, on a stock
# that is NOT matched by a similar index move, is flagged as a
# suspected unadjusted corporate action (split/bonus) rather than a
# genuine gap -- genuine one-day equity moves this large are rare
# outside circuit-limit events, which NSE itself caps well below this.
SUSPECTED_CORP_ACTION_THRESHOLD = 0.15


def detect_missing_candles(df: pd.DataFrame, start: date, end: date) -> List[date]:
    """Compare the dates actually present against the NSE trading
    calendar for [start, end] and return the ones that are missing.
    A handful of misses right at the edges of the current dataset's
    coverage window are expected and not a bug; misses in the middle
    of an otherwise-continuous series usually are."""
    if df.empty:
        return trading_days_between(start, end)
    present = set(pd.to_datetime(df["date"]).dt.date)
    expected = trading_days_between(start, end)
    return [d for d in expected if d not in present]


def detect_duplicates(df: pd.DataFrame, key_cols: List[str] = ("symbol", "date")) -> pd.DataFrame:
    """Return the rows that share a (symbol, date) key with at least
    one other row -- exactly the defect found in the Phase 1 audit's
    daily_ohlcv table, where session.merge() on a record with no
    primary key set silently inserted a new row every ingestion run
    instead of updating the existing one."""
    key_cols = [c for c in key_cols if c in df.columns]
    if not key_cols:
        return pd.DataFrame()
    dupe_mask = df.duplicated(subset=key_cols, keep=False)
    return df[dupe_mask].sort_values(key_cols)


def detect_bad_ohlc(df: pd.DataFrame) -> pd.DataFrame:
    """Rows that are internally inconsistent or non-physical:
    high < low, high below open/close, low above open/close,
    non-positive prices, or negative volume."""
    if df.empty:
        return df
    bad = (
        (df["high"] < df["low"])
        | (df["high"] < df["open"])
        | (df["high"] < df["close"])
        | (df["low"] > df["open"])
        | (df["low"] > df["close"])
        | (df["open"] <= 0)
        | (df["close"] <= 0)
        | (df.get("volume", pd.Series([0] * len(df))) < 0)
    )
    return df[bad]


def detect_timezone_inconsistencies(df: pd.DataFrame) -> List[str]:
    """Return a list of problems found in the 'date' column's dtype --
    e.g. a tz-aware datetime that slipped through instead of a plain
    date. A provider bug here silently shifts every date by a day
    around midnight IST/UTC boundaries, which corrupts every rolling
    indicator computed downstream."""
    problems = []
    if df.empty or "date" not in df.columns:
        return problems
    sample = df["date"].iloc[0]
    if hasattr(sample, "tzinfo") and sample.tzinfo is not None:
        problems.append("date column is timezone-aware; expected naive calendar dates")
    if pd.api.types.is_datetime64_any_dtype(df["date"]):
        problems.append("date column is datetime64, not plain date objects -- check for silent time-of-day drift")
    return problems


def detect_suspected_corporate_actions(df: pd.DataFrame, index_df: pd.DataFrame = None) -> pd.DataFrame:
    """Flag large overnight close-to-close moves that are not matched
    by a similar index move on the same day -- a signature of an
    unadjusted split/bonus rather than a real price gap. This DETECTS
    candidates for review; it does not attempt to adjust history
    automatically (that adjustment logic, and sourcing a confirmed
    corporate-actions feed, is deliberately out of scope for M1 --
    flagged as a known limitation)."""
    if df.empty or len(df) < 2:
        return pd.DataFrame()
    d = df.sort_values("date").copy()
    d["prior_close"] = d["close"].shift(1)
    d["pct_change"] = (d["close"] - d["prior_close"]) / d["prior_close"]
    suspects = d[d["pct_change"].abs() >= SUSPECTED_CORP_ACTION_THRESHOLD].copy()
    if suspects.empty or index_df is None or index_df.empty:
        return suspects
    idx = index_df.sort_values("date").copy()
    idx["prior_close"] = idx["close"].shift(1)
    idx["index_pct_change"] = (idx["close"] - idx["prior_close"]) / idx["prior_close"]
    idx_by_date = idx.set_index("date")["index_pct_change"]
    suspects["index_pct_change"] = suspects["date"].map(idx_by_date)
    # Only keep it flagged if the index did NOT move anywhere near as much --
    # a genuine market-wide gap (e.g. a Monday after a weekend news event)
    # shouldn't be misreported as a corporate action.
    suspects = suspects[
        suspects["index_pct_change"].isna()
        | (suspects["pct_change"].abs() - suspects["index_pct_change"].abs() > 0.08)
    ]
    return suspects


def validate_symbol_ohlcv(df: pd.DataFrame, symbol: str, start: date, end: date,
                           index_df: pd.DataFrame = None) -> List[Dict]:
    """Run every check above against one symbol's data and return a
    flat list of issue dicts, ready to be written to
    DataQualityIssue (src/utils/database_models.py)."""
    issues = []

    for d in detect_missing_candles(df, start, end):
        issues.append({"table_name": "daily_ohlcv", "symbol": symbol, "date": d,
                        "issue_type": "MISSING_CANDLE", "detail": f"No row for {symbol} on {d}"})

    dupes = detect_duplicates(df)
    for d in sorted(set(pd.to_datetime(dupes["date"]).dt.date)) if not dupes.empty else []:
        count = len(dupes[pd.to_datetime(dupes["date"]).dt.date == d])
        issues.append({"table_name": "daily_ohlcv", "symbol": symbol, "date": d,
                        "issue_type": "DUPLICATE", "detail": f"{count} rows for {symbol} on {d}"})

    bad = detect_bad_ohlc(df)
    for _, row in bad.iterrows():
        issues.append({"table_name": "daily_ohlcv", "symbol": symbol, "date": row["date"],
                        "issue_type": "BAD_OHLC",
                        "detail": f"O={row['open']} H={row['high']} L={row['low']} C={row['close']} V={row.get('volume')}"})

    for problem in detect_timezone_inconsistencies(df):
        issues.append({"table_name": "daily_ohlcv", "symbol": symbol, "date": None,
                        "issue_type": "TIMEZONE", "detail": problem})

    suspects = detect_suspected_corporate_actions(df, index_df)
    for _, row in suspects.iterrows():
        issues.append({"table_name": "daily_ohlcv", "symbol": symbol, "date": row["date"],
                        "issue_type": "UNADJUSTED_JUMP",
                        "detail": f"{row['pct_change']:.1%} close-to-close move, unmatched by index"})

    return issues


def log_issues(issues: List[Dict]):
    """Persist a batch of issues to the data_quality_issues table."""
    if not issues:
        return
    from src.utils.database_models import get_session, DataQualityIssue
    session = get_session()
    try:
        for issue in issues:
            session.add(DataQualityIssue(**issue))
        session.commit()
        logger.warning(f"Logged {len(issues)} data quality issue(s)")
    except Exception as e:
        session.rollback()
        logger.error(f"Failed to log data quality issues: {e}")
    finally:
        session.close()
