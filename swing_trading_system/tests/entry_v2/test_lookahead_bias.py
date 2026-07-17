"""Look-ahead bias regression tests -- mirrors
tests/selection/test_engine.py::test_no_look_ahead_bias_future_data_does_not_change_the_output
and tests/regime/test_sector_engine.py's equivalent check, applied to
every new V2 module: shocking data STRICTLY AFTER as_of must never
change a result computed AS OF as_of. This is the standing prohibition
this entire project has enforced since M2, and every one of V2's new
Compression / Volume / Relative-Strength-Acceleration / full-pipeline
computations is checked here independently."""
from src.entry_v2 import config as v2_config
from src.entry_v2 import rs_redesign as v2_rs
from src.entry_v2.compression import compute_compression
from src.entry_v2.engine import EntryEngineV2
from src.entry_v2.volume_signals import compute_volume_signals
from tests.entry_v2.scenario_helpers import (
    compressed_then_breakout_df, dates, rs_acceleration_universe,
)
from tests.selection.scenario_helpers import benchmark_df, allowing_regime_output, preferred_sector_ranking


def _shock_future_rows(df, as_of):
    shocked = df.copy()
    mask = shocked["date"] > as_of
    shocked.loc[mask, "close"] = shocked.loc[mask, "close"] * 10.0
    shocked.loc[mask, "high"] = shocked.loc[mask, "high"] * 10.0
    shocked.loc[mask, "low"] = shocked.loc[mask, "low"] * 10.0
    shocked.loc[mask, "volume"] = shocked.loc[mask, "volume"] * 50.0
    return shocked


def test_compression_score_unaffected_by_future_data():
    d = dates(260)
    as_of = d[150].date()
    df = compressed_then_breakout_df(d, compressed_days=45, breakout_on_last=True)
    shocked = _shock_future_rows(df, as_of)

    a = compute_compression(df, as_of)
    b = compute_compression(shocked, as_of)
    assert a.available == b.available
    assert a.score == b.score
    assert a.is_compressed == b.is_compressed


def test_volume_signals_unaffected_by_future_data():
    d = dates(260)
    as_of = d[150].date()
    df = compressed_then_breakout_df(d, compressed_days=45, breakout_on_last=True)
    shocked = _shock_future_rows(df, as_of)

    a = compute_volume_signals(df, as_of)
    b = compute_volume_signals(shocked, as_of)
    assert a.dryup_detected == b.dryup_detected
    assert a.expansion_detected == b.expansion_detected
    assert a.expansion_ratio == b.expansion_ratio


def test_rs_acceleration_unaffected_by_future_data():
    d = dates(260)
    as_of = d[150].date()
    stock_data, bench = rs_acceleration_universe(d)
    shocked_data = {sym: _shock_future_rows(df, as_of) for sym, df in stock_data.items()}
    shocked_bench = _shock_future_rows(bench, as_of)

    current_a = v2_rs.rank_universe_by_relative_strength(stock_data, bench, as_of)
    current_b = v2_rs.rank_universe_by_relative_strength(shocked_data, shocked_bench, as_of)
    assert current_a == current_b

    past_a = v2_rs.rank_universe_by_relative_strength(stock_data, bench, as_of,
                                                        sessions_back=v2_config.RS_RANK_DERIVATIVE_LOOKBACK_DAYS)
    past_b = v2_rs.rank_universe_by_relative_strength(shocked_data, shocked_bench, as_of,
                                                        sessions_back=v2_config.RS_RANK_DERIVATIVE_LOOKBACK_DAYS)
    assert past_a == past_b


def test_full_engine_select_unaffected_by_future_data():
    d = dates(260)
    as_of = d[150].date()
    bdf = benchmark_df(d)
    ro = allowing_regime_output(as_of, "BULL")
    sr = preferred_sector_ranking("IT")
    df = compressed_then_breakout_df(d, base_price=3500, compressed_days=45, seed=1)
    stock_data = {"TCS": df}

    out_a = EntryEngineV2().select(as_of, "CUSTOM", ro, sr, stock_data, bdf,
                                    capital=1_000_000, custom_symbols=["TCS"])

    shocked = _shock_future_rows(df, as_of)
    bdf_shocked = _shock_future_rows(bdf, as_of)
    out_b = EntryEngineV2().select(as_of, "CUSTOM", ro, sr, {"TCS": shocked}, bdf_shocked,
                                    capital=1_000_000, custom_symbols=["TCS"])

    assert len(out_a.recommendations) == len(out_b.recommendations)
    if out_a.recommendations:
        assert out_a.recommendations[0].composite_score == out_b.recommendations[0].composite_score
        assert out_a.recommendations[0].risk.entry == out_b.recommendations[0].risk.entry
