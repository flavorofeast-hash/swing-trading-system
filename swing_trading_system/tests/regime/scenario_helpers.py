"""Synthetic market data builders shared by the regime engine's unit
and scenario tests. Nothing here touches the database -- every test
using these helpers exercises src/regime/ as pure functions over
DataFrames, per the module's own design."""
import numpy as np
import pandas as pd


def price_series(dates, start_price, daily_drift_pct, daily_vol_pct, seed=1, vol_base=1_500_000, vol_trend=0.0):
    """A business-day OHLCV series with a given average daily drift
    and volatility (both in percent), deterministic given `seed`."""
    rng = np.random.default_rng(seed)
    n = len(dates)
    returns = rng.normal(daily_drift_pct / 100, daily_vol_pct / 100, n)
    close = start_price * np.cumprod(1 + returns)
    high = close * (1 + np.abs(rng.normal(0, 0.003, n)))
    low = close * (1 - np.abs(rng.normal(0, 0.003, n)))
    open_ = np.concatenate([[start_price], close[:-1]]) * (1 + rng.normal(0, 0.0008, n))
    volume = np.clip(vol_base * (1 + vol_trend * np.arange(n) / max(n, 1)) *
                      (1 + rng.normal(0, 0.15, n)), 1, None)
    return pd.DataFrame({"date": [d.date() for d in dates], "open": open_, "high": high,
                          "low": low, "close": close, "volume": volume})


def crash_day(df: pd.DataFrame, day_index: int, decline_pct: float, vol_multiple: float = 3.0):
    """Overwrite one day in an existing series with a sharp single-day
    decline on heavy volume -- used to construct Panic scenarios."""
    df = df.copy()
    prev_close = df["close"].iloc[day_index - 1]
    new_close = prev_close * (1 + decline_pct / 100)
    df.loc[day_index, "close"] = new_close
    df.loc[day_index, "open"] = prev_close
    df.loc[day_index, "high"] = prev_close * 1.001
    df.loc[day_index, "low"] = new_close * 0.995
    df.loc[df.index[day_index], "volume"] = df["volume"].iloc[day_index] * vol_multiple
    return df


def flat_metric(dates, value):
    return pd.DataFrame({"date": [d.date() for d in dates], "value": value})


def breadth_series(dates, pct_above_50dma, pct_above_200dma):
    n = len(dates)
    return pd.DataFrame({
        "date": [d.date() for d in dates],
        "pct_above_50dma": _as_array(pct_above_50dma, n),
        "pct_above_200dma": _as_array(pct_above_200dma, n),
    })


def advance_decline_series(dates, advances, declines):
    n = len(dates)
    return pd.DataFrame({
        "date": [d.date() for d in dates],
        "advances": _as_array(advances, n), "declines": _as_array(declines, n),
    })


def new_high_low_series(dates, new_highs, new_lows):
    n = len(dates)
    return pd.DataFrame({
        "date": [d.date() for d in dates],
        "new_highs": _as_array(new_highs, n), "new_lows": _as_array(new_lows, n),
    })


def volume_breadth_series(dates, advancing_volume, declining_volume):
    n = len(dates)
    return pd.DataFrame({
        "date": [d.date() for d in dates],
        "advancing_volume": _as_array(advancing_volume, n), "declining_volume": _as_array(declining_volume, n),
    })


def _as_array(value, n):
    if np.isscalar(value):
        return np.full(n, value, dtype=float)
    arr = np.asarray(value, dtype=float)
    assert len(arr) == n
    return arr


def build_scenario(dates, nifty_drift, nifty_vol, banknifty_drift, banknifty_vol,
                    vix_level, pct_above_50dma, pct_above_200dma, advances, declines,
                    new_highs, new_lows, adv_vol, dec_vol, seed=1):
    """Assemble a full engine-input dict for a stretch of dates, all
    dimensions pointed consistently at the same narrative (e.g. all
    bullish, or all bearish) unless a test deliberately wants
    conflicting inputs."""
    n = len(dates)
    nifty = price_series(dates, 20000, nifty_drift, nifty_vol, seed=seed)
    banknifty = price_series(dates, 45000, banknifty_drift, banknifty_vol, seed=seed + 1)
    vix = pd.DataFrame({"date": [d.date() for d in dates], "open": vix_level, "high": vix_level,
                         "low": vix_level, "close": _as_array(vix_level, n), "volume": 0})
    return {
        "nifty": nifty, "banknifty": banknifty, "vix": vix,
        "breadth": breadth_series(dates, pct_above_50dma, pct_above_200dma),
        "advance_decline": advance_decline_series(dates, advances, declines),
        "new_high_low": new_high_low_series(dates, new_highs, new_lows),
        "volume_breadth": volume_breadth_series(dates, adv_vol, dec_vol),
    }


def run_engine_over_range(engine, data: dict, dates, evaluate_from_index=0):
    """Call engine.evaluate() once per date in `dates[evaluate_from_index:]`,
    in order, and return the final RegimeOutput. Earlier dates are
    still available to every call because indicators.slice_to_as_of
    filters each DataFrame down to <= as_of internally -- passing the
    same full DataFrames every call is correct and mirrors how a daily
    live/backtest caller would repeatedly hand in "everything through
    today"."""
    output = None
    for d in dates[evaluate_from_index:]:
        output = engine.evaluate(d.date(), data)
    return output


def oscillating_series(dates, center_price, amplitude_pct=3.0, cycle_days=40, noise_pct=0.3, seed=1,
                        vol_base=1_500_000):
    """A range-bound (mean-reverting) OHLCV series -- a sine wave
    around center_price plus small noise. Used for NEUTRAL/SIDEWAYS/
    HIGH_VOLATILITY test scenarios, where a pure zero-drift random walk
    would be misleading: with no mean reversion, a random walk can
    wander arbitrarily far from its start over hundreds of days even
    at zero average drift, which does not represent a genuinely
    range-bound market."""
    import numpy as np
    rng = np.random.default_rng(seed)
    n = len(dates)
    t = np.arange(n)
    wave = amplitude_pct / 100 * np.sin(2 * np.pi * t / cycle_days)
    noise = rng.normal(0, noise_pct / 100, n)
    close = center_price * (1 + wave + noise)
    high = close * (1 + np.abs(rng.normal(0, 0.003, n)))
    low = close * (1 - np.abs(rng.normal(0, 0.003, n)))
    open_ = np.concatenate([[center_price], close[:-1]]) * (1 + rng.normal(0, 0.0008, n))
    volume = np.clip(vol_base * (1 + rng.normal(0, 0.15, n)), 1, None)
    return __import__("pandas").DataFrame({"date": [d.date() for d in dates], "open": open_, "high": high,
                          "low": low, "close": close, "volume": volume})
