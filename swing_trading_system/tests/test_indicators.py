"""M0 foundations: sanity checks on the existing indicator/scoring code
as it stands today. These do NOT validate the strategy is good -- that
redesign is Phase 3, milestones M2/M3. They only confirm the current
calculations still run and produce values in the expected mathematical
range, so refactors in later milestones have a regression baseline."""
import numpy as np
import pandas as pd
import pytest


def _synthetic_ohlcv(n=260, start=100.0, drift=0.15, seed=7):
    rng = np.random.default_rng(seed)
    returns = rng.normal(loc=drift / 100, scale=1.2 / 100, size=n)
    close = start * np.cumprod(1 + returns)
    high = close * (1 + np.abs(rng.normal(0, 0.004, n)))
    low = close * (1 - np.abs(rng.normal(0, 0.004, n)))
    open_ = close * (1 + rng.normal(0, 0.002, n))
    volume = rng.integers(200_000, 800_000, n)
    dates = pd.date_range("2024-01-01", periods=n, freq="B")
    return pd.DataFrame({
        "date": dates.date, "open": open_, "high": high,
        "low": low, "close": close, "volume": volume,
    })


def test_technical_indicators_run_and_stay_in_range():
    from src.screeners.technical_indicators import TechnicalIndicatorCalculator

    df = TechnicalIndicatorCalculator().calculate_all(_synthetic_ohlcv())
    tail = df.dropna(subset=["rsi_14", "atr_14"]).tail(20)

    assert (tail["rsi_14"].between(0, 100)).all()
    assert (tail["atr_14"] > 0).all()
    assert (tail["ema_20"] > 0).all()


def test_insufficient_history_returns_unmodified_frame():
    from src.screeners.technical_indicators import TechnicalIndicatorCalculator

    short_df = _synthetic_ohlcv(n=50)
    result = TechnicalIndicatorCalculator().calculate_all(short_df)
    assert "ema_20" not in result.columns  # bails out before adding indicators


@pytest.mark.xfail(
    reason=(
        "Known defect from the Phase 1 audit: target_1 is defined as "
        "entry + 2*risk, so risk_reward = (target_1-entry)/risk always "
        "equals 2.0 regardless of the setup. This test documents the "
        "current (broken) behaviour and is EXPECTED TO FAIL once M3 "
        "replaces the scoring/entry engine with the structural, "
        "independently-derived stop/target from the Phase 3 design doc. "
        "When it starts failing, delete this test -- that's the fix "
        "landing, not a regression."
    ),
    strict=True,
)
def test_master_screener_risk_reward_is_NOT_a_constant():
    from src.screeners.master_screener import MasterScreener

    screener = MasterScreener()
    df = _synthetic_ohlcv(n=260, drift=0.25, seed=1)
    df = screener.tech_calc.calculate_all(df)
    latest = df.iloc[-1]
    entry, stop, targets = screener._calculate_levels(df, latest)
    risk = entry - stop
    rr_a = (targets[0] - entry) / risk

    df2 = _synthetic_ohlcv(n=260, drift=0.6, seed=2)
    df2 = screener.tech_calc.calculate_all(df2)
    latest2 = df2.iloc[-1]
    entry2, stop2, targets2 = screener._calculate_levels(df2, latest2)
    risk2 = entry2 - stop2
    rr_b = (targets2[0] - entry2) / risk2

    # Two very differently-shaped setups should not produce the identical
    # risk:reward ratio -- if they do, R:R carries no information.
    assert rr_a != pytest.approx(rr_b)
