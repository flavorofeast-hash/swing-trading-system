from datetime import date
import pandas as pd
import pytest


def _good_df(symbol="TEST", start=date(2025, 1, 1), n=5):
    from src.utils.trading_calendar import trading_days_between, is_trading_day
    from datetime import timedelta
    days = []
    d = start
    while len(days) < n:
        if is_trading_day(d):
            days.append(d)
        d += timedelta(days=1)
    return pd.DataFrame({
        "date": days, "symbol": symbol,
        "open": [100, 101, 102, 103, 104][:n], "high": [101, 102, 103, 104, 105][:n],
        "low": [99, 100, 101, 102, 103][:n], "close": [100.5, 101.5, 102.5, 103.5, 104.5][:n],
        "volume": [1000, 1100, 1200, 1300, 1400][:n],
    })


def test_detect_missing_candles_flags_a_gap():
    from src.data.validation import detect_missing_candles
    df = _good_df(n=5)
    dropped = df.drop(df.index[2])  # remove the middle trading day
    missing = detect_missing_candles(dropped, df["date"].min(), df["date"].max())
    assert df.iloc[2]["date"] in missing


def test_detect_missing_candles_empty_range_is_clean():
    from src.data.validation import detect_missing_candles
    df = _good_df(n=5)
    missing = detect_missing_candles(df, df["date"].min(), df["date"].max())
    assert missing == []


def test_detect_duplicates_finds_repeated_symbol_date():
    from src.data.validation import detect_duplicates
    df = _good_df(n=3)
    dup_row = df.iloc[[0]]
    df_with_dupe = pd.concat([df, dup_row], ignore_index=True)
    dupes = detect_duplicates(df_with_dupe)
    assert len(dupes) == 2  # the original + its duplicate


def test_detect_bad_ohlc_flags_high_below_low():
    from src.data.validation import detect_bad_ohlc
    df = _good_df(n=1)
    df.loc[0, "high"] = 50  # now high < low, physically impossible
    bad = detect_bad_ohlc(df)
    assert len(bad) == 1


def test_detect_bad_ohlc_passes_clean_data():
    from src.data.validation import detect_bad_ohlc
    df = _good_df(n=5)
    assert detect_bad_ohlc(df).empty


def test_suspected_corporate_action_flagged_without_index_confirmation():
    from src.data.validation import detect_suspected_corporate_actions
    df = _good_df(n=3)
    df.loc[2, "close"] = df.loc[1, "close"] * 0.5  # a 50% overnight drop, e.g. an unadjusted 1:1 bonus
    suspects = detect_suspected_corporate_actions(df)
    assert len(suspects) == 1


def test_suspected_corporate_action_not_flagged_when_index_moved_similarly():
    from src.data.validation import detect_suspected_corporate_actions
    df = _good_df(n=3)
    df.loc[2, "close"] = df.loc[1, "close"] * 0.85  # -15% single day move
    index_df = df.copy()
    index_df["close"] = index_df["close"]  # index fell by the same proportion -- a real market-wide gap
    suspects = detect_suspected_corporate_actions(df, index_df)
    assert suspects.empty


def test_validate_symbol_ohlcv_aggregates_all_checks():
    from src.data.validation import validate_symbol_ohlcv
    df = _good_df(n=5)
    df.loc[0, "high"] = 1  # inject a bad-OHLC row
    issues = validate_symbol_ohlcv(df, "TEST", df["date"].min(), df["date"].max())
    types = {i["issue_type"] for i in issues}
    assert "BAD_OHLC" in types
