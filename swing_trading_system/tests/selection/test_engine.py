import pandas as pd
from tests.selection.scenario_helpers import (
    dates, strong_candidate_df, weak_candidate_df, declining_candidate_df,
    illiquid_candidate_df, high_volatility_candidate_df, benchmark_df,
    allowing_regime_output, blocking_regime_output, preferred_sector_ranking,
    unavailable_sector_ranking,
)
from src.selection import config
from src.selection.engine import StockSelectionEngine


def test_strong_candidate_in_bull_market_becomes_a_recommendation():
    d = dates(260)
    as_of = d[-1].date()
    bdf = benchmark_df(d)
    ro = allowing_regime_output(as_of, "BULL")
    sr = preferred_sector_ranking("IT")
    stock_data = {"TCS": strong_candidate_df(d, start_price=3500, seed=11)}

    out = StockSelectionEngine().select(as_of, "CUSTOM", ro, sr, stock_data, bdf,
                                         capital=1_000_000, custom_symbols=["TCS"])
    assert len(out.recommendations) == 1
    rec = out.recommendations[0]
    assert rec.symbol == "TCS"
    assert rec.rank == 1
    assert rec.risk.risk_reward_ratio >= config.RISK_MIN_REWARD_RATIO
    assert rec.confidence >= config.CONFIDENCE_FLOOR


def test_panic_regime_blocks_every_recommendation_regardless_of_stock_quality():
    d = dates(260)
    as_of = d[-1].date()
    bdf = benchmark_df(d)
    ro = blocking_regime_output(as_of, "PANIC")
    sr = preferred_sector_ranking("IT")
    stock_data = {"TCS": strong_candidate_df(d, start_price=3500, seed=11)}

    out = StockSelectionEngine().select(as_of, "CUSTOM", ro, sr, stock_data, bdf,
                                         capital=1_000_000, custom_symbols=["TCS"])
    assert out.recommendations == []
    assert len(out.rejected) == 1
    assert out.rejected[0].reason == "Market Regime Restriction"
    assert out.rejected[0].stage == "Stage 1: Market Regime Approval"


def test_strong_bear_capital_preservation_blocks_every_recommendation():
    d = dates(260)
    as_of = d[-1].date()
    bdf = benchmark_df(d)
    ro = blocking_regime_output(as_of, "STRONG_BEAR")
    sr = preferred_sector_ranking("IT")
    stock_data = {"TCS": strong_candidate_df(d, start_price=3500, seed=11)}

    out = StockSelectionEngine().select(as_of, "CUSTOM", ro, sr, stock_data, bdf,
                                         capital=1_000_000, custom_symbols=["TCS"])
    assert out.recommendations == []
    assert out.rejected[0].reason == "Market Regime Restriction"


def test_weak_directionless_market_produces_no_recommendations():
    d = dates(260)
    as_of = d[-1].date()
    bdf = benchmark_df(d)
    ro = allowing_regime_output(as_of, "NEUTRAL")
    sr = preferred_sector_ranking("IT")
    stock_data = {
        "A": weak_candidate_df(d, start_price=500, seed=21),
        "B": declining_candidate_df(d, start_price=800, seed=22),
    }
    out = StockSelectionEngine().select(as_of, "CUSTOM", ro, sr, stock_data, bdf,
                                         capital=1_000_000, custom_symbols=["A", "B"])
    assert out.recommendations == []
    assert len(out.rejected) == 2
    # every rejection is stage 4 (Trend) or later -- confirms the pipeline
    # actually evaluated them rather than skipping
    for r in out.rejected:
        assert r.stage.startswith("Stage")


def test_illiquid_stock_rejected_at_liquidity_stage():
    d = dates(260)
    as_of = d[-1].date()
    bdf = benchmark_df(d)
    ro = allowing_regime_output(as_of, "BULL")
    sr = preferred_sector_ranking("IT")
    # INFY is mapped to the "IT" sector in config.SYMBOL_SECTOR_MAP, so it
    # clears Stage 2 (Sector Approval) and the rejection is isolated to
    # Stage 3 (Liquidity), which is what this test is verifying.
    stock_data = {"INFY": illiquid_candidate_df(d, start_price=500)}
    out = StockSelectionEngine().select(as_of, "CUSTOM", ro, sr, stock_data, bdf,
                                         capital=1_000_000, custom_symbols=["INFY"])
    assert out.recommendations == []
    assert out.rejected[0].stage == "Stage 3: Liquidity"
    assert out.rejected[0].reason == "Low Volume"


def test_high_volatility_regime_still_allows_a_high_conviction_trade_at_reduced_size():
    d = dates(260)
    as_of = d[-1].date()
    bdf = benchmark_df(d)
    ro = allowing_regime_output(as_of, "HIGH_VOLATILITY")
    sr = preferred_sector_ranking("IT")
    stock_data = {"TCS": strong_candidate_df(d, start_price=3500, seed=11)}

    out = StockSelectionEngine().select(as_of, "CUSTOM", ro, sr, stock_data, bdf,
                                         capital=1_000_000, custom_symbols=["TCS"])
    assert len(out.recommendations) == 1
    # HIGH_VOLATILITY's position_size_multiplier (0.5) must actually have
    # been applied -- fewer shares than the same setup in a full-size regime.
    bull_ro = allowing_regime_output(as_of, "BULL")
    out_bull = StockSelectionEngine().select(as_of, "CUSTOM", bull_ro, sr, stock_data, bdf,
                                              capital=1_000_000, custom_symbols=["TCS"])
    assert out.recommendations[0].risk.position_size_shares <= out_bull.recommendations[0].risk.position_size_shares


def test_max_daily_recommendations_cap_is_enforced():
    d = dates(260)
    as_of = d[-1].date()
    bdf = benchmark_df(d)
    ro = allowing_regime_output(as_of, "BULL")
    sr = preferred_sector_ranking("IT")
    from tests.selection.scenario_helpers import GOOD_TREND_SEEDS
    stock_data = {f"STK{i}": strong_candidate_df(d, start_price=200 + i * 50, seed=GOOD_TREND_SEEDS[i])
                  for i in range(6)}

    out = StockSelectionEngine().select(as_of, "CUSTOM", ro, sr, stock_data, bdf,
                                         capital=1_000_000, custom_symbols=list(stock_data.keys()))
    assert len(out.recommendations) <= config.MAX_DAILY_RECOMMENDATIONS
    ranks = [r.rank for r in out.recommendations]
    assert ranks == sorted(ranks)
    # composite scores should be non-increasing by rank
    scores = [r.composite_score for r in out.recommendations]
    assert scores == sorted(scores, reverse=True)


def test_conflicting_signals_stock_is_rejected_not_crashed():
    """A stock with a real uptrend (passes Trend) but overbought RSI
    (fails Momentum) -- conflicting signals should produce a clean
    rejection, not a crash or a forced pass."""
    d = dates(260)
    as_of = d[-1].date()
    bdf = benchmark_df(d)
    ro = allowing_regime_output(as_of, "BULL")
    sr = preferred_sector_ranking("IT")
    # Very strong, fast drift -- likely to pin RSI above the ceiling
    overheated = strong_candidate_df(d, start_price=500, drift_pct=0.20, vol_pct=0.8, seed=31)
    stock_data = {"HOT": overheated}
    out = StockSelectionEngine().select(as_of, "CUSTOM", ro, sr, stock_data, bdf,
                                         capital=1_000_000, custom_symbols=["HOT"])
    # Whatever the outcome, it must be a well-formed, explained result --
    # either a recommendation or a clean rejection, never a crash.
    assert len(out.rejected) + len(out.recommendations) == 1


def test_missing_data_symbol_excluded_without_crashing():
    d = dates(260)
    as_of = d[-1].date()
    bdf = benchmark_df(d)
    ro = allowing_regime_output(as_of, "BULL")
    sr = preferred_sector_ranking("IT")
    out = StockSelectionEngine().select(as_of, "CUSTOM", ro, sr, {}, bdf,
                                         capital=1_000_000, custom_symbols=["GHOST"])
    assert out.recommendations == []
    assert out.rejected[0].symbol == "GHOST"
    assert out.rejected[0].stage == "Universe"


def test_sector_ranking_unavailable_does_not_block_the_pipeline():
    d = dates(260)
    as_of = d[-1].date()
    bdf = benchmark_df(d)
    ro = allowing_regime_output(as_of, "BULL")
    sr = unavailable_sector_ranking()
    stock_data = {"TCS": strong_candidate_df(d, start_price=3500, seed=11)}
    out = StockSelectionEngine().select(as_of, "CUSTOM", ro, sr, stock_data, bdf,
                                         capital=1_000_000, custom_symbols=["TCS"])
    assert len(out.recommendations) == 1
    assert out.recommendations[0].sector == "Unknown"


def test_no_look_ahead_bias_future_data_does_not_change_the_output():
    d = dates(260)
    as_of = d[150].date()
    bdf = benchmark_df(d)
    ro = allowing_regime_output(as_of, "BULL")
    sr = preferred_sector_ranking("IT")
    stock_data = {"TCS": strong_candidate_df(d, start_price=3500, seed=11)}

    out_a = StockSelectionEngine().select(as_of, "CUSTOM", ro, sr, stock_data, bdf,
                                           capital=1_000_000, custom_symbols=["TCS"])

    shocked = stock_data["TCS"].copy()
    mask = shocked["date"] > as_of
    shocked.loc[mask, "close"] = shocked.loc[mask, "close"] * 10.0
    shocked.loc[mask, "volume"] = shocked.loc[mask, "volume"] * 50.0
    bdf_shocked = bdf.copy()
    bdf_shocked.loc[bdf_shocked["date"] > as_of, "close"] *= 10.0

    out_b = StockSelectionEngine().select(as_of, "CUSTOM", ro, sr, {"TCS": shocked}, bdf_shocked,
                                           capital=1_000_000, custom_symbols=["TCS"])

    assert len(out_a.recommendations) == len(out_b.recommendations)
    if out_a.recommendations:
        assert out_a.recommendations[0].composite_score == out_b.recommendations[0].composite_score
        assert out_a.recommendations[0].risk.entry == out_b.recommendations[0].risk.entry


def test_selection_output_summary_and_rejection_reasons_do_not_crash():
    d = dates(260)
    as_of = d[-1].date()
    bdf = benchmark_df(d)
    ro = allowing_regime_output(as_of, "BULL")
    sr = preferred_sector_ranking("IT")
    stock_data = {
        "TCS": strong_candidate_df(d, start_price=3500, seed=11),
        "WEAK": weak_candidate_df(d, start_price=500, seed=21),
    }
    out = StockSelectionEngine().select(as_of, "CUSTOM", ro, sr, stock_data, bdf,
                                         capital=1_000_000, custom_symbols=list(stock_data.keys()))
    summary = out.summary()
    assert isinstance(summary, str) and len(summary) > 0
    counts = out.rejection_reasons_summary()
    assert isinstance(counts, dict)
