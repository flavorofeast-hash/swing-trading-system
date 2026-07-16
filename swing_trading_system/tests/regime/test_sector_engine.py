import pandas as pd
from tests.regime.scenario_helpers import price_series


def _dates(n, start="2023-01-02"):
    return pd.bdate_range(start, periods=n)


def test_rank_orders_sectors_by_blended_relative_strength():
    from src.regime.sector_engine import SectorEngine
    dates = _dates(200)
    benchmark = price_series(dates, 20000, daily_drift_pct=0.03, daily_vol_pct=0.5, seed=1)
    sectors = {
        "IT": price_series(dates, 30000, daily_drift_pct=0.12, daily_vol_pct=0.6, seed=2),       # strong outperformer
        "BANKING": price_series(dates, 40000, daily_drift_pct=0.03, daily_vol_pct=0.5, seed=3),  # roughly in-line
        "METAL": price_series(dates, 8000, daily_drift_pct=-0.10, daily_vol_pct=0.9, seed=4),     # strong laggard
        "PHARMA": price_series(dates, 15000, daily_drift_pct=0.06, daily_vol_pct=0.5, seed=5),    # moderate outperformer
    }
    engine = SectorEngine()
    ranking = engine.rank(dates[-1].date(), sectors, benchmark)

    assert ranking.available is True
    assert len(ranking.ranks) == 4
    # IT should outrank METAL given the drift differential vs benchmark
    it_rank = ranking.rank_of("IT")
    metal_rank = ranking.rank_of("METAL")
    assert it_rank < metal_rank
    assert "IT" in ranking.preferred_sectors()
    assert "METAL" in ranking.avoided_sectors()
    # ranks are a contiguous 1..n sequence with no gaps or duplicates
    assert sorted(r.rank for r in ranking.ranks) == [1, 2, 3, 4]


def test_rank_withheld_when_fewer_than_minimum_sectors():
    from src.regime.sector_engine import SectorEngine, MIN_SECTORS_FOR_RANKING
    dates = _dates(200)
    benchmark = price_series(dates, 20000, daily_drift_pct=0.03, daily_vol_pct=0.5, seed=1)
    sectors = {
        "IT": price_series(dates, 30000, daily_drift_pct=0.12, daily_vol_pct=0.6, seed=2),
        "BANKING": price_series(dates, 40000, daily_drift_pct=0.03, daily_vol_pct=0.5, seed=3),
    }
    assert len(sectors) < MIN_SECTORS_FOR_RANKING
    engine = SectorEngine()
    ranking = engine.rank(dates[-1].date(), sectors, benchmark)

    assert ranking.available is False
    assert ranking.ranks == []
    assert len(ranking.warnings) >= 1


def test_rank_withheld_when_benchmark_history_too_short():
    from src.regime.sector_engine import SectorEngine
    dates = _dates(50)  # shorter than the 126-day RS window + 1
    benchmark = price_series(dates, 20000, daily_drift_pct=0.03, daily_vol_pct=0.5, seed=1)
    sectors = {
        "IT": price_series(dates, 30000, daily_drift_pct=0.12, daily_vol_pct=0.6, seed=2),
        "BANKING": price_series(dates, 40000, daily_drift_pct=0.03, daily_vol_pct=0.5, seed=3),
        "METAL": price_series(dates, 8000, daily_drift_pct=-0.10, daily_vol_pct=0.9, seed=4),
    }
    engine = SectorEngine()
    ranking = engine.rank(dates[-1].date(), sectors, benchmark)

    assert ranking.available is False
    assert "Benchmark" in ranking.warnings[0]


def test_rank_skips_sectors_with_insufficient_individual_history_but_still_ranks_the_rest():
    from src.regime.sector_engine import SectorEngine
    dates = _dates(200)
    short_dates = _dates(60)
    benchmark = price_series(dates, 20000, daily_drift_pct=0.03, daily_vol_pct=0.5, seed=1)
    sectors = {
        "IT": price_series(dates, 30000, daily_drift_pct=0.12, daily_vol_pct=0.6, seed=2),
        "BANKING": price_series(dates, 40000, daily_drift_pct=0.03, daily_vol_pct=0.5, seed=3),
        "METAL": price_series(dates, 8000, daily_drift_pct=-0.10, daily_vol_pct=0.9, seed=4),
        "NEWLY_LISTED_SECTOR": price_series(short_dates, 5000, daily_drift_pct=0.05, daily_vol_pct=0.5, seed=6),
    }
    engine = SectorEngine()
    ranking = engine.rank(dates[-1].date(), sectors, benchmark)

    assert ranking.available is True
    assert "NEWLY_LISTED_SECTOR" not in [r.sector for r in ranking.ranks]
    assert any("NEWLY_LISTED_SECTOR" in w for w in ranking.warnings)
    assert len(ranking.ranks) == 3


def test_rank_respects_as_of_and_does_not_use_future_data():
    """Look-ahead-bias check: two calls differing only in data that lives
    after as_of must produce identical rankings."""
    from src.regime.sector_engine import SectorEngine
    dates = _dates(200)
    as_of = dates[150].date()
    benchmark = price_series(dates, 20000, daily_drift_pct=0.03, daily_vol_pct=0.5, seed=1)
    sectors = {
        "IT": price_series(dates, 30000, daily_drift_pct=0.12, daily_vol_pct=0.6, seed=2),
        "BANKING": price_series(dates, 40000, daily_drift_pct=0.03, daily_vol_pct=0.5, seed=3),
        "METAL": price_series(dates, 8000, daily_drift_pct=-0.10, daily_vol_pct=0.9, seed=4),
    }
    engine = SectorEngine()
    ranking_a = engine.rank(as_of, sectors, benchmark)

    # Now corrupt everything *after* as_of with a wild opposite move -- since
    # rank() must only look at rows <= as_of, this must not change the result.
    future_shocked = {}
    for name, df in sectors.items():
        df2 = df.copy()
        mask = df2["date"] > as_of
        df2.loc[mask, "close"] = df2.loc[mask, "close"] * 5.0
        future_shocked[name] = df2
    bench2 = benchmark.copy()
    bench2.loc[bench2["date"] > as_of, "close"] = bench2.loc[bench2["date"] > as_of, "close"] * 5.0

    ranking_b = engine.rank(as_of, future_shocked, bench2)

    assert [r.sector for r in ranking_a.ranks] == [r.sector for r in ranking_b.ranks]
    assert [round(r.rs_score, 6) for r in ranking_a.ranks] == [round(r.rs_score, 6) for r in ranking_b.ranks]


def test_breadth_pct_uptrend_matches_fraction_above_ema50():
    from src.regime.sector_engine import SectorEngine
    dates = _dates(200)
    benchmark = price_series(dates, 20000, daily_drift_pct=0.03, daily_vol_pct=0.5, seed=1)
    sectors = {
        "IT": price_series(dates, 30000, daily_drift_pct=0.12, daily_vol_pct=0.6, seed=2),       # uptrend
        "BANKING": price_series(dates, 40000, daily_drift_pct=0.10, daily_vol_pct=0.6, seed=3),  # uptrend
        "METAL": price_series(dates, 8000, daily_drift_pct=-0.10, daily_vol_pct=0.9, seed=4),     # downtrend
        "PHARMA": price_series(dates, 15000, daily_drift_pct=-0.08, daily_vol_pct=0.7, seed=5),   # downtrend
    }
    engine = SectorEngine()
    ranking = engine.rank(dates[-1].date(), sectors, benchmark)

    manual_pct = 100 * sum(1 for r in ranking.ranks if r.in_uptrend) / len(ranking.ranks)
    assert ranking.breadth_pct_uptrend == manual_pct
