"""Synthetic per-stock OHLCV builders and regime/sector fixtures shared
by the Stock Selection Engine's test suite. Reuses
tests.regime.scenario_helpers.price_series for the underlying random
walk construction rather than re-implementing it."""
from datetime import date
from typing import Dict, List, Optional
import numpy as np
import pandas as pd

from tests.regime.scenario_helpers import price_series
from src.regime.models import RegimeOutput
from src.regime.config import REGIME_RULES
from src.regime.sector_engine import SectorRank, SectorRanking

# Seeds verified (by direct sweep during test development) to produce a
# strong_candidate_df() series that clears every filter stage AND every
# entry confirmation at the default drift/vol -- not every seed does,
# since a random walk's realized path can undershoot its average drift
# over 260 sessions. Tests needing more than one independent "strong"
# stock pull from this list rather than guessing seeds.
GOOD_TREND_SEEDS = [11, 15, 31, 35, 37, 43, 46, 50, 55, 59, 60, 64, 68, 73, 78]


def dates(n, start="2023-01-02"):
    return pd.bdate_range(start, periods=n)


def strong_candidate_df(d, start_price=500.0, drift_pct=0.045, vol_pct=1.2, seed=11,
                         force_breakout=True, force_volume_spike=True) -> pd.DataFrame:
    """A clean, sustained uptrend with, by default, a fresh breakout and
    a volume spike on the final session -- built to clear every filter
    stage and every entry confirmation, for "happy path" tests. Default
    drift/vol/seed are deliberately tuned (see GOOD_TREND_SEEDS) to land
    RSI in the constructive 50-75 band (config.MOMENTUM_RSI_FLOOR/
    CEILING), ADX above the trend-strength floor, and ATR% inside the
    workable volatility band -- a real "buy the breakout" setup, not a
    parabolic blow-off top or a random walk that happens to drift up."""
    df = price_series(d, start_price, drift_pct, vol_pct, seed=seed, vol_base=2_000_000)
    if force_breakout:
        prior_high = df["high"].iloc[:-1].tail(20).max()
        last_close = df["close"].iloc[-1]
        if last_close <= prior_high:
            bump = (prior_high * 1.004) / last_close
            for col in ("open", "high", "low", "close"):
                df.loc[df.index[-1], col] = df[col].iloc[-1] * bump
    if force_volume_spike:
        df.loc[df.index[-1], "volume"] = df["volume"].iloc[-20:-1].mean() * 2.0
    return df


def weak_candidate_df(d, start_price=500.0, seed=2) -> pd.DataFrame:
    """A directionless, low-conviction series -- should fail the Trend
    filter (Stage 4) at minimum."""
    return price_series(d, start_price, daily_drift_pct=0.0, daily_vol_pct=0.3, seed=seed, vol_base=2_000_000)


def declining_candidate_df(d, start_price=500.0, seed=3) -> pd.DataFrame:
    """A sustained downtrend -- should fail Trend (Stage 4)."""
    return price_series(d, start_price, daily_drift_pct=-0.12, daily_vol_pct=1.0, seed=seed, vol_base=2_000_000)


def illiquid_candidate_df(d, start_price=500.0, seed=15) -> pd.DataFrame:
    """A strong uptrend but with tiny volume -- should pass Trend but
    fail Liquidity (Stage 3). Uses a GOOD_TREND_SEEDS seed so it
    actually clears Trend/Momentum/Volatility first, isolating the
    Liquidity failure."""
    df = strong_candidate_df(d, start_price, seed=seed)
    df["volume"] = df["volume"] / 5000.0  # collapse turnover well below the floor
    return df


def high_volatility_candidate_df(d, start_price=500.0, seed=2) -> pd.DataFrame:
    """An uptrend with extreme daily swings -- should fail the
    Volatility filter (Stage 8). daily_vol_pct=8.0 with seed=2 verified
    (by direct sweep) to realize an ATR% comfortably above
    config.VOLATILITY_ATR_PCT_MAX (~9.9% vs the 6.0% ceiling) -- lower
    vol_pct values or other seeds do not reliably breach the ceiling
    since a random walk's realized volatility doesn't track its input
    parameter exactly over a finite sample."""
    return price_series(d, start_price, daily_drift_pct=0.20, daily_vol_pct=8.0, seed=seed, vol_base=2_000_000)


def benchmark_df(d, drift_pct=0.03, vol_pct=0.6, seed=100) -> pd.DataFrame:
    return price_series(d, 20000, drift_pct, vol_pct, seed=seed)


def allowing_regime_output(as_of: date, regime_name: str = "BULL") -> RegimeOutput:
    rules = REGIME_RULES[regime_name]
    return RegimeOutput(
        as_of=as_of, regime=regime_name, raw_regime=regime_name, composite_score=70.0, confidence=75,
        trading_bias=rules["trading_bias"], max_exposure_pct=rules["max_exposure_pct"],
        position_size_multiplier=rules["position_size_multiplier"], max_positions=rules["max_positions"],
        allow_new_buys=rules["allow_new_buys"], capital_preservation=rules["capital_preservation"],
        reasons=["synthetic fixture"], dimension_scores={}, warnings=[],
    )


def blocking_regime_output(as_of: date, regime_name: str = "PANIC") -> RegimeOutput:
    return allowing_regime_output(as_of, regime_name)


def preferred_sector_ranking(sector_name: str = "IT", total_sectors: int = 4) -> SectorRanking:
    ranks = [SectorRank(sector_name, rs_score=10.0, momentum_21d_pct=5.0, in_uptrend=True, rank=1, status="PREFERRED")]
    for i in range(2, total_sectors + 1):
        ranks.append(SectorRank(f"OTHER_{i}", rs_score=-2.0 * i, momentum_21d_pct=-1.0, in_uptrend=False,
                                 rank=i, status="AVOIDED" if i == total_sectors else "NEUTRAL"))
    return SectorRanking(as_of=date(2024, 1, 1), available=True, ranks=ranks, breadth_pct_uptrend=40.0)


def unavailable_sector_ranking() -> SectorRanking:
    return SectorRanking(as_of=date(2024, 1, 1), available=False, ranks=[], breadth_pct_uptrend=0.0,
                          warnings=["Only 2 sector(s) with sufficient data"])
