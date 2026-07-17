"""Synthetic OHLCV builders for Entry Engine V2's test suite. Kept
separate from tests/selection/scenario_helpers.py and
tests/backtest/scenario_helpers.py (imported alongside them where
useful, e.g. for regression/integration tests) because V2's new
dimensions -- compression, volume dry-up/expansion, support retest,
higher-low structure, relative-strength acceleration -- need
purpose-built, precisely-controlled series that those two modules'
existing builders do not attempt to produce.
"""
from datetime import date
from typing import List
import numpy as np
import pandas as pd


def dates(n: int, start: str = "2023-01-02") -> pd.DatetimeIndex:
    return pd.bdate_range(start, periods=n)


def _base_ohlcv(d, close: np.ndarray, high_extra: np.ndarray, low_extra: np.ndarray,
                 volume: np.ndarray) -> pd.DataFrame:
    open_ = np.concatenate([[close[0]], close[:-1]])
    high = close * (1 + np.abs(high_extra))
    low = close * (1 - np.abs(low_extra))
    return pd.DataFrame({"date": [x.date() for x in d], "open": open_, "high": high,
                          "low": low, "close": close, "volume": volume})


def compressed_then_breakout_df(d, base_price: float = 500.0, compressed_days: int = 45,
                                 seed: int = 1, breakout_on_last: bool = True,
                                 breakout_pct: float = 0.06, breakout_vol_multiple: float = 4.0) -> pd.DataFrame:
    """A normal-volatility random walk for the first stretch of
    sessions (establishing a real trailing distribution to be tight
    RELATIVE to), followed by `compressed_days` sessions of a much
    tighter range (genuine compression). Optionally, the final session
    gets a sharp range expansion plus a volume spike -- the
    resolution."""
    n = len(d)
    rng = np.random.default_rng(seed)
    pre_n = n - compressed_days
    assert pre_n > 30, "need enough pre-compression history to build a real trailing distribution"

    pre_returns = rng.normal(0.0004, 0.022, pre_n)
    pre_close = base_price * np.cumprod(1 + pre_returns)
    comp_returns = rng.normal(0.0, 0.0025, compressed_days)
    comp_close = pre_close[-1] * np.cumprod(1 + comp_returns)
    close = np.concatenate([pre_close, comp_close])

    high_extra = np.concatenate([np.abs(rng.normal(0, 0.012, pre_n)), np.abs(rng.normal(0, 0.0015, compressed_days))])
    low_extra = np.concatenate([np.abs(rng.normal(0, 0.012, pre_n)), np.abs(rng.normal(0, 0.0015, compressed_days))])
    volume = np.full(n, 2_000_000.0) * (1 + rng.normal(0, 0.05, n))
    volume = np.clip(volume, 1.0, None)

    df = _base_ohlcv(d, close, high_extra, low_extra, volume)
    if breakout_on_last:
        last = len(df) - 1
        new_close = float(df["close"].iloc[last]) * (1 + breakout_pct)
        df.loc[last, "close"] = new_close
        df.loc[last, "high"] = new_close * 1.01
        df.loc[last, "low"] = min(df["low"].iloc[last], float(df["open"].iloc[last]))
        df.loc[last, "volume"] = float(df["volume"].iloc[-10:-1].mean()) * breakout_vol_multiple
    return df


def flat_no_compression_df(d, base_price: float = 500.0, seed: int = 2, daily_vol_pct: float = 1.5,
                            widen_last_days: int = 20, widen_factor: float = 3.0) -> pd.DataFrame:
    """A moderate-volatility random walk, with the final
    `widen_last_days` sessions' range and daily moves deliberately
    AMPLIFIED (not tightened) relative to the rest of the series --
    guarantees these final sessions are genuinely among the WIDEST in
    their own trailing window, the negative control for compression
    tests (as opposed to relying on a uniform-volatility series
    happening not to drift into a quiet patch by chance, which is not
    reliable at these sample sizes)."""
    n = len(d)
    rng = np.random.default_rng(seed)
    returns = rng.normal(0.0002, daily_vol_pct / 100, n)
    returns[-widen_last_days:] *= widen_factor
    close = base_price * np.cumprod(1 + returns)
    high_extra = np.abs(rng.normal(0, daily_vol_pct / 100 / 2, n))
    low_extra = np.abs(rng.normal(0, daily_vol_pct / 100 / 2, n))
    high_extra[-widen_last_days:] *= widen_factor
    low_extra[-widen_last_days:] *= widen_factor
    volume = np.clip(np.full(n, 2_000_000.0) * (1 + rng.normal(0, 0.15, n)), 1.0, None)
    return _base_ohlcv(d, close, high_extra, low_extra, volume)


def declining_volume_df(d, base_price: float = 500.0, seed: int = 3,
                         decline_days: int = 15, expansion_on_last: bool = False) -> pd.DataFrame:
    """Flat-ish price, with volume monotonically (with small noise)
    declining over the final `decline_days` sessions -- for Volume
    Dry-Up tests. Optionally spikes the very last day's volume back up
    (for Volume Expansion tests layered on top of a dry-up)."""
    n = len(d)
    rng = np.random.default_rng(seed)
    returns = rng.normal(0.0001, 0.01, n)
    close = base_price * np.cumprod(1 + returns)
    high_extra = np.abs(rng.normal(0, 0.004, n))
    low_extra = np.abs(rng.normal(0, 0.004, n))

    pre_n = n - decline_days
    assert pre_n > 20
    pre_volume = np.clip(np.full(pre_n, 2_000_000.0) * (1 + rng.normal(0, 0.1, pre_n)), 1.0, None)
    decline_factor = np.linspace(1.0, 0.35, decline_days)
    decline_volume = np.clip(2_000_000.0 * decline_factor * (1 + rng.normal(0, 0.03, decline_days)), 1.0, None)
    volume = np.concatenate([pre_volume, decline_volume])

    df = _base_ohlcv(d, close, high_extra, low_extra, volume)
    if expansion_on_last:
        last = len(df) - 1
        df.loc[last, "volume"] = float(df["volume"].iloc[-21:-1].mean()) * 3.0
    return df


def breakout_then_retest_df(d, base_price: float = 500.0, seed: int = 4,
                             tail_days: int = 20) -> pd.DataFrame:
    """A quiet, flat base with one clean, controlled resistance level
    (base_price * 1.03), then within the final `tail_days` sessions: a
    clear breakout above that level, followed by a retracement that
    settles back to just above the broken level (a retest) by the
    final session -- for Support Retest tests. The resistance level is
    deliberately deterministic (not a by-product of a random walk) so
    this fixture behaves the same way regardless of `seed`."""
    n = len(d)
    rng = np.random.default_rng(seed)
    pre_n = n - tail_days
    assert pre_n > 70

    pre_close = base_price + rng.normal(0, base_price * 0.003, pre_n)
    pre_high_extra = np.abs(rng.normal(0, 0.004, pre_n))
    pre_low_extra = np.abs(rng.normal(0, 0.004, pre_n))

    resistance = base_price * 1.03
    # Force one specific day, well within the pre-window's trailing-60
    # lookback from the tail, to be the clean resistance high; keep
    # every other pre-window high safely below it.
    resistance_idx = pre_n - 30
    pre_high = pre_close * (1 + pre_high_extra)
    pre_high = np.minimum(pre_high, base_price * 1.012)   # cap every other day well under resistance
    pre_high[resistance_idx] = resistance
    pre_low = pre_close * (1 - pre_low_extra)

    breakout_peak = resistance * 1.05
    retest_level = resistance * 1.005   # settles 0.5% above resistance -- inside the 2% retest tolerance
    tail_close = np.linspace(breakout_peak, retest_level, tail_days)
    tail_high = tail_close * 1.006
    tail_low = np.minimum(tail_close * 0.995, tail_close)

    close = np.concatenate([pre_close, tail_close])
    high = np.concatenate([pre_high, tail_high])
    low = np.concatenate([pre_low, tail_low])
    open_ = np.concatenate([[close[0]], close[:-1]])
    volume = np.clip(np.full(n, 2_000_000.0) * (1 + rng.normal(0, 0.1, n)), 1.0, None)
    return pd.DataFrame({"date": [x.date() for x in d], "open": open_, "high": high,
                          "low": low, "close": close, "volume": volume})


def higher_low_df(d, base_price: float = 500.0, seed: int = 5) -> pd.DataFrame:
    """A gentle uptrend where the most recent swing low is
    unambiguously higher than the swing low before it."""
    n = len(d)
    rng = np.random.default_rng(seed)
    returns = rng.normal(0.0015, 0.012, n)
    close = base_price * np.cumprod(1 + returns)
    high_extra = np.abs(rng.normal(0, 0.006, n))
    low_extra = np.abs(rng.normal(0, 0.006, n))
    volume = np.clip(np.full(n, 2_000_000.0) * (1 + rng.normal(0, 0.1, n)), 1.0, None)
    df = _base_ohlcv(d, close, high_extra, low_extra, volume)
    # Force an unambiguous, deep prior low around 30 sessions back and
    # a shallower, clearly higher low in the most recent window.
    prior_idx = n - 25
    recent_idx = n - 5
    df.loc[prior_idx, "low"] = df["close"].iloc[prior_idx] * 0.85
    df.loc[recent_idx, "low"] = df["close"].iloc[recent_idx] * 0.97
    return df


def rs_acceleration_universe(d, seed_a: int = 10, seed_b: int = 11, num_mid: int = 4):
    """A small universe for Relative Strength Acceleration tests: ACCEL
    starts flat/underperforming and accelerates into outperformance
    over the final ~20-session window; LEADER outperforms early and
    flattens out late; MID_0..MID_{num_mid-1} track the benchmark
    closely throughout, giving the cross-sectional percentile rank
    room to move (with only 2 symbols, rank is degenerate -- always 0
    or 100 regardless of trajectory). Returns (stock_data dict,
    benchmark_df)."""
    n = len(d)
    rng_bench = np.random.default_rng(99)
    bench_returns = rng_bench.normal(0.0003, 0.01, n)
    bench_close = 20000 * np.cumprod(1 + bench_returns)
    benchmark_df = _base_ohlcv(d, bench_close, np.abs(rng_bench.normal(0, 0.002, n)),
                                np.abs(rng_bench.normal(0, 0.002, n)), np.full(n, 5_000_000.0))

    stock_data = {}

    rng_a = np.random.default_rng(seed_a)
    accel_returns = bench_returns.copy()
    accel_returns[: n - 20] += rng_a.normal(-0.0005, 0.003, n - 20)   # underperforming early
    accel_returns[n - 20 :] += rng_a.normal(0.006, 0.003, 20)          # accelerating late
    accel_close = 500.0 * np.cumprod(1 + accel_returns)
    stock_data["ACCEL"] = _base_ohlcv(d, accel_close, np.abs(rng_a.normal(0, 0.006, n)),
                                       np.abs(rng_a.normal(0, 0.006, n)),
                                       np.clip(np.full(n, 1_500_000.0) * (1 + rng_a.normal(0, 0.1, n)), 1.0, None))

    rng_b = np.random.default_rng(seed_b)
    leader_returns = bench_returns.copy()
    leader_returns[: n - 20] += rng_b.normal(0.006, 0.003, n - 20)     # outperforming early
    leader_returns[n - 20 :] += rng_b.normal(-0.0005, 0.003, 20)       # flattening out late
    leader_close = 500.0 * np.cumprod(1 + leader_returns)
    stock_data["LEADER"] = _base_ohlcv(d, leader_close, np.abs(rng_b.normal(0, 0.006, n)),
                                        np.abs(rng_b.normal(0, 0.006, n)),
                                        np.clip(np.full(n, 1_500_000.0) * (1 + rng_b.normal(0, 0.1, n)), 1.0, None))

    for i in range(num_mid):
        rng_m = np.random.default_rng(200 + i)
        mid_returns = bench_returns.copy() + rng_m.normal(0.0, 0.002, n)
        mid_close = 500.0 * np.cumprod(1 + mid_returns)
        stock_data[f"MID_{i}"] = _base_ohlcv(d, mid_close, np.abs(rng_m.normal(0, 0.006, n)),
                                              np.abs(rng_m.normal(0, 0.006, n)),
                                              np.clip(np.full(n, 1_500_000.0) * (1 + rng_m.normal(0, 0.1, n)), 1.0, None))

    return stock_data, benchmark_df


def shallow_pullback_df(d, base_price: float = 500.0, seed: int = 11, pullback_pct: float = 3.5,
                         pullback_days: int = 4):
    """Built on tests.selection.scenario_helpers.strong_candidate_df's
    GOOD_TREND_SEEDS-verified uptrend (so it reliably clears V1's
    Trend filter/gate, which the Pullback pathway still requires --
    see engine.py's module docstring), with the final `pullback_days`
    sessions pulled back `pullback_pct`% off the recent swing high --
    a genuine Model 3.1 (Pullback Into Established Trend) positive
    case."""
    from tests.selection.scenario_helpers import strong_candidate_df
    df = strong_candidate_df(d, start_price=base_price, seed=seed, force_breakout=False, force_volume_spike=False)
    n = len(df)
    swing_high = float(df["high"].tail(40).max())
    target = swing_high * (1 - pullback_pct / 100)
    for i in range(n - pullback_days, n):
        df.loc[i, "close"] = target
        df.loc[i, "high"] = target * 1.005
        df.loc[i, "low"] = target * 0.99
    return df


def stable_volume_df(d, base_price: float = 500.0, seed: int = 8):
    """Flat-ish price, with volume on a mild, deterministic RISING
    trend throughout (never declining) -- a reliable negative control
    for Volume Dry-Up tests. flat_no_compression_df's volume field is
    plain noise around a constant level, which by chance can still
    register more "below the running average" sessions than the
    dry-up threshold at these window sizes; an explicit uptrend avoids
    that flakiness entirely."""
    n = len(d)
    rng = np.random.default_rng(seed)
    returns = rng.normal(0.0001, 0.01, n)
    close = base_price * np.cumprod(1 + returns)
    high_extra = np.abs(rng.normal(0, 0.004, n))
    low_extra = np.abs(rng.normal(0, 0.004, n))
    rising = np.linspace(1.0, 1.6, n)
    volume = np.clip(2_000_000.0 * rising * (1 + rng.normal(0, 0.05, n)), 1.0, None)
    return _base_ohlcv(d, close, high_extra, low_extra, volume)
