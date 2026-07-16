from datetime import date
import pandas as pd
import pytest
from tests.regime.scenario_helpers import price_series
import pandas as pd


def _dates(n, start="2023-01-02"):
    return pd.bdate_range(start, periods=n)


def test_trend_score_high_for_established_uptrend():
    from src.regime.indicators import trend_score
    dates = _dates(260)
    df = price_series(dates, 20000, daily_drift_pct=0.12, daily_vol_pct=0.6, seed=1)
    result = trend_score(df, df["date"].iloc[-1], "NIFTY")
    assert result.available
    assert result.score >= 65, f"expected a high trend score in a clean uptrend, got {result.score}"


def test_trend_score_low_for_established_downtrend():
    from src.regime.indicators import trend_score
    dates = _dates(260)
    df = price_series(dates, 20000, daily_drift_pct=-0.15, daily_vol_pct=0.7, seed=2)
    result = trend_score(df, df["date"].iloc[-1], "NIFTY")
    assert result.available
    assert result.score <= 35, f"expected a low trend score in a clean downtrend, got {result.score}"


def test_trend_score_unavailable_with_insufficient_history():
    from src.regime.indicators import trend_score
    dates = _dates(50)
    df = price_series(dates, 20000, 0.1, 0.5, seed=3)
    result = trend_score(df, df["date"].iloc[-1], "NIFTY")
    assert result.available is False


def test_vix_score_monotonically_decreasing_with_vix_level():
    from src.regime.indicators import vix_score
    d = date(2024, 1, 2)
    low_vix = pd.DataFrame({"date": [d], "close": [11.0]})
    high_vix = pd.DataFrame({"date": [d], "close": [35.0]})
    low_score = vix_score(low_vix, d).score
    high_score = vix_score(high_vix, d).score
    assert low_score > high_score


def test_breadth_score_averages_the_two_inputs():
    from src.regime.indicators import breadth_score
    d = date(2024, 1, 2)
    df = pd.DataFrame({"date": [d], "pct_above_50dma": [70.0], "pct_above_200dma": [50.0]})
    result = breadth_score(df, d)
    assert result.score == pytest.approx(60.0)


def test_advance_decline_score_above_50_when_advances_dominate():
    from src.regime.indicators import advance_decline_score
    d = date(2024, 1, 2)
    df = pd.DataFrame({"date": [d], "advances": [40], "declines": [10]})
    result = advance_decline_score(df, d)
    assert result.score > 50


def test_new_high_low_score_extremes():
    from src.regime.indicators import new_high_low_score
    d = date(2024, 1, 2)
    all_highs = pd.DataFrame({"date": [d], "new_highs": [20], "new_lows": [0]})
    all_lows = pd.DataFrame({"date": [d], "new_highs": [0], "new_lows": [20]})
    assert new_high_low_score(all_highs, d).score == pytest.approx(100.0)
    assert new_high_low_score(all_lows, d).score == pytest.approx(0.0)


def test_volume_breadth_score_reflects_advancing_share():
    from src.regime.indicators import volume_breadth_score
    d = date(2024, 1, 2)
    df = pd.DataFrame({"date": [d], "advancing_volume": [80.0], "declining_volume": [20.0]})
    result = volume_breadth_score(df, d)
    assert result.score == pytest.approx(80.0)


def test_momentum_score_positive_for_rising_market():
    from src.regime.indicators import momentum_score
    dates = _dates(70)
    df = price_series(dates, 20000, daily_drift_pct=0.2, daily_vol_pct=0.4, seed=4)
    result = momentum_score(df, df["date"].iloc[-1])
    assert result.available
    assert result.score > 60


def test_distribution_day_count_detects_down_days_on_higher_volume():
    from src.regime.indicators import distribution_day_count
    dates = _dates(40)
    df = price_series(dates, 20000, 0.05, 0.3, seed=5, vol_base=1_000_000)
    # Force 6 clean distribution days within the trailing window.
    for i in range(20, 26):
        df.loc[i, "close"] = df["close"].iloc[i - 1] * 0.995
        df.loc[i, "volume"] = df["volume"].iloc[i - 1] * 2
    count = distribution_day_count(df, df["date"].iloc[-1], window=25)
    assert count >= 6


def test_single_day_change_pct_matches_manual_calc():
    from src.regime.indicators import single_day_change_pct
    dates = _dates(5)
    df = price_series(dates, 20000, 0, 0, seed=6)
    df.loc[4, "close"] = df["close"].iloc[3] * 0.97
    change = single_day_change_pct(df, df["date"].iloc[-1])
    assert change == pytest.approx(-3.0, abs=0.01)


def test_missing_data_returns_unavailable_not_a_crash():
    from src.regime.indicators import vix_score, breadth_score, advance_decline_score, new_high_low_score, volume_breadth_score
    d = date(2024, 1, 2)
    empty = pd.DataFrame()
    for fn in (vix_score, breadth_score, advance_decline_score, new_high_low_score, volume_breadth_score):
        result = fn(empty, d)
        assert result.available is False
        assert result.score == 50.0  # neutral placeholder, excluded from the composite by the engine
