import pandas as pd
import pytest
from tests.regime.scenario_helpers import build_scenario, run_engine_over_range, oscillating_series, price_series, crash_day


def _dates(n, start="2023-01-02"):
    return pd.bdate_range(start, periods=n)


def _steady_bull(n=260, seed=1):
    dates = _dates(n)
    data = build_scenario(dates, nifty_drift=0.10, nifty_vol=0.6, banknifty_drift=0.10, banknifty_vol=0.7,
                           vix_level=13.0, pct_above_50dma=72, pct_above_200dma=68, advances=32, declines=18,
                           new_highs=14, new_lows=2, adv_vol=65, dec_vol=35, seed=seed)
    return dates, data


def test_strong_bull_classification():
    from src.regime.engine import MarketRegimeEngine
    dates, data = _steady_bull()
    engine = MarketRegimeEngine()
    output = run_engine_over_range(engine, data, dates, evaluate_from_index=215)
    assert output.regime in ("STRONG_BULL", "BULL")
    assert output.allow_new_buys is True
    assert output.confidence >= 50


def test_strong_bear_classification():
    from src.regime.engine import MarketRegimeEngine
    dates = _dates(260)
    data = build_scenario(dates, nifty_drift=-0.14, nifty_vol=0.9, banknifty_drift=-0.16, banknifty_vol=1.0,
                           vix_level=24.0, pct_above_50dma=18, pct_above_200dma=22, advances=12, declines=38,
                           new_highs=1, new_lows=18, adv_vol=30, dec_vol=70, seed=10)
    engine = MarketRegimeEngine()
    output = run_engine_over_range(engine, data, dates, evaluate_from_index=215)
    assert output.regime in ("WEAK_BEAR", "STRONG_BEAR")
    assert output.capital_preservation == (output.regime == "STRONG_BEAR")


def test_panic_classification_on_vix_spike():
    from src.regime.engine import MarketRegimeEngine
    dates, data = _steady_bull(n=260)
    data["vix"].loc[data["vix"].index[-1], "close"] = 38.0
    engine = MarketRegimeEngine()
    output = run_engine_over_range(engine, data, dates, evaluate_from_index=215)
    assert output.regime == "PANIC"
    assert output.allow_new_buys is False
    assert output.max_exposure_pct == 0
    assert output.capital_preservation is True


def test_panic_classification_on_single_day_crash():
    from src.regime.engine import MarketRegimeEngine
    dates, data = _steady_bull(n=260)
    data["nifty"] = crash_day(data["nifty"], len(data["nifty"]) - 1, decline_pct=-4.5)
    engine = MarketRegimeEngine()
    output = run_engine_over_range(engine, data, dates, evaluate_from_index=215)
    assert output.regime == "PANIC"


def test_neutral_or_sideways_in_a_range_bound_market():
    from src.regime.engine import MarketRegimeEngine
    dates = _dates(260)
    data = build_scenario(dates, nifty_drift=0.0, nifty_vol=0.0, banknifty_drift=0.0, banknifty_vol=0.0,
                           vix_level=15.5, pct_above_50dma=50, pct_above_200dma=50, advances=25, declines=25,
                           new_highs=6, new_lows=6, adv_vol=50, dec_vol=50, seed=20)
    # amplitude_pct=0.0 -- a flat center price with small noise only. A genuine
    # sine-wave oscillation (amplitude > 0) produces real EMA crossovers that
    # hysteresis can correctly "stick" on past a cycle peak (e.g. confirmed BULL
    # held through the decline back to neutral) -- that's correct engine
    # behavior, not a range-bound market, so it's the wrong fixture for this test.
    data["nifty"] = oscillating_series(dates, 20000, amplitude_pct=0.0, cycle_days=40, noise_pct=0.15, seed=20)
    data["banknifty"] = oscillating_series(dates, 45000, amplitude_pct=0.0, cycle_days=40, noise_pct=0.15, seed=21)
    engine = MarketRegimeEngine()
    output = run_engine_over_range(engine, data, dates, evaluate_from_index=215)
    assert output.regime in ("NEUTRAL", "SIDEWAYS")


def test_high_volatility_overlay_when_no_clear_trend():
    from src.regime.engine import MarketRegimeEngine
    dates = _dates(260)
    data = build_scenario(dates, nifty_drift=0.0, nifty_vol=0.0, banknifty_drift=0.0, banknifty_vol=0.0,
                           vix_level=23.0, pct_above_50dma=50, pct_above_200dma=48, advances=26, declines=24,
                           new_highs=6, new_lows=6, adv_vol=50, dec_vol=50, seed=21)
    # Same flat-price construction as the range-bound test above (amplitude_pct=0.0),
    # but with VIX at 23 (>= HIGH_VOL_VIX_MIN=20). The engine's HIGH_VOLATILITY
    # overlay (engine.py step 6) applies whenever the raw base band is NEUTRAL or
    # SIDEWAYS and VIX is elevated -- this fixture is a genuinely flat/no-trend
    # market, so the overlay should fire.
    data["nifty"] = oscillating_series(dates, 20000, amplitude_pct=0.0, cycle_days=40, noise_pct=0.15, seed=22)
    data["banknifty"] = oscillating_series(dates, 45000, amplitude_pct=0.0, cycle_days=40, noise_pct=0.15, seed=23)
    engine = MarketRegimeEngine()
    output = run_engine_over_range(engine, data, dates, evaluate_from_index=215)
    assert output.regime == "HIGH_VOLATILITY"
    assert output.capital_preservation is False


def test_hysteresis_prevents_single_day_flip_flop():
    from src.regime.engine import MarketRegimeEngine
    dates, data = _steady_bull(n=260)
    engine = MarketRegimeEngine()
    established = run_engine_over_range(engine, data, dates, evaluate_from_index=215)
    official_before = established.regime

    dip_data = {k: v.copy() for k, v in data.items()}
    extra_dates = pd.bdate_range(dates[-1] + pd.Timedelta(days=1), periods=1)
    one_more_day = price_series(extra_dates, dip_data["nifty"]["close"].iloc[-1], daily_drift_pct=-2.0,
                                 daily_vol_pct=0.1, seed=99)
    dip_data["nifty"] = pd.concat([dip_data["nifty"], one_more_day], ignore_index=True)
    output = engine.evaluate(extra_dates[0].date(), dip_data)
    assert output.regime == official_before, (
        "a single adverse session should not be enough to flip the official regime "
        "given CONFIRMATION_DAYS > 1 -- that's what hysteresis is for"
    )


def test_panic_entry_is_immediate_no_hysteresis_delay():
    from src.regime.engine import MarketRegimeEngine
    dates, data = _steady_bull(n=260)
    engine = MarketRegimeEngine()
    run_engine_over_range(engine, data, dates, evaluate_from_index=215)

    extra_dates = pd.bdate_range(dates[-1] + pd.Timedelta(days=1), periods=1)
    data["vix"] = pd.concat([data["vix"], pd.DataFrame({
        "date": [extra_dates[0].date()], "open": [38.0], "high": [38.0], "low": [38.0], "close": [38.0], "volume": [0],
    })], ignore_index=True)
    output = engine.evaluate(extra_dates[0].date(), data)
    assert output.regime == "PANIC", "Panic must be entered immediately, without waiting for confirmation"


def test_missing_dimension_lowers_confidence_but_does_not_crash():
    from src.regime.engine import MarketRegimeEngine
    dates, data = _steady_bull()
    engine_full = MarketRegimeEngine()
    full_output = run_engine_over_range(engine_full, data, dates, evaluate_from_index=215)

    degraded = dict(data)
    degraded["breadth"] = pd.DataFrame()
    degraded["advance_decline"] = pd.DataFrame()
    engine_degraded = MarketRegimeEngine()
    degraded_output = run_engine_over_range(engine_degraded, degraded, dates, evaluate_from_index=215)

    assert degraded_output.confidence <= full_output.confidence
    assert len(degraded_output.warnings) >= 2


def test_conflicting_nifty_banknifty_signals_reduce_confidence():
    from src.regime.engine import MarketRegimeEngine
    dates = _dates(260)
    data = build_scenario(dates, nifty_drift=0.12, nifty_vol=0.5, banknifty_drift=-0.15, banknifty_vol=0.9,
                           vix_level=16, pct_above_50dma=55, pct_above_200dma=52, advances=28, declines=22,
                           new_highs=10, new_lows=6, adv_vol=55, dec_vol=45, seed=30)
    engine = MarketRegimeEngine()
    output = run_engine_over_range(engine, data, dates, evaluate_from_index=215)
    assert output.confidence < 100


def test_completely_empty_data_does_not_crash_and_is_low_confidence():
    from src.regime.engine import MarketRegimeEngine
    empty = {k: pd.DataFrame() for k in ("nifty", "banknifty", "vix", "breadth",
                                          "advance_decline", "new_high_low", "volume_breadth")}
    engine = MarketRegimeEngine()
    output = engine.evaluate(_dates(1)[0].date(), empty)
    from src.regime.config import ALL_REGIMES
    assert output.regime in ALL_REGIMES
    assert output.confidence <= 50


def test_holiday_date_as_of_still_evaluates_using_last_available_data():
    from src.regime.engine import MarketRegimeEngine
    from datetime import date
    dates, data = _steady_bull()
    engine = MarketRegimeEngine()
    last_trading_day_output = run_engine_over_range(engine, data, dates, evaluate_from_index=215)
    holiday_output = engine.evaluate(date(2025, 1, 26), data)
    from src.regime.config import ALL_REGIMES
    assert holiday_output.regime in ALL_REGIMES
    assert holiday_output.regime == last_trading_day_output.regime
