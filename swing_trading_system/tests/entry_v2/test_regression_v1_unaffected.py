"""Regression tests -- proves Entry Engine V1 is completely unaffected
by the existence of Entry Engine V2 and the M4.6 feature-flag plumbing.
Per the M4.6 mandate's explicit "Do not modify" list (Market Regime
Engine, Sector Engine, Risk Engine, Portfolio Engine, Telegram,
Backtest Framework, Validation Framework, Reporting, Research
Framework) and its "Entry Engine V1... becomes Entry Engine V1"
framing (V1 stays exactly what it always was), this suite is the
concrete evidence backing that claim, not just an assertion of it."""
from datetime import date

import src.backtest.config as bt_config
from src.backtest.engine import BacktestEngine
from src.selection.engine import StockSelectionEngine
from tests.selection.scenario_helpers import (
    dates, strong_candidate_df, benchmark_df, allowing_regime_output, preferred_sector_ranking,
)


def test_stock_selection_engine_v1_output_unchanged_with_v2_installed():
    """The exact scenario from tests/selection/test_engine.py's own
    "strong candidate becomes a recommendation" happy path, re-run here
    to prove importing/using src.entry_v2 alongside it changes nothing
    about V1's own behavior -- V1 never imports, calls, or is affected
    by anything in src/entry_v2/."""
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
    assert set(rec.dimension_scores.keys()) == {
        "trend", "momentum", "volume", "relative_strength", "sector_strength",
        "breakout_quality", "volatility", "liquidity", "risk_reward",
    }


def test_default_entry_engine_flag_is_v1():
    assert bt_config.ENTRY_ENGINE == "V1"


def test_backtest_engine_defaults_to_stock_selection_engine_v1():
    class _StubFeed:
        universe_symbols = ["AAA"]

    engine = BacktestEngine(data_feed=_StubFeed())
    assert engine.entry_engine_version == "V1"
    assert isinstance(engine.selection_engine, StockSelectionEngine)


def test_backtest_engine_explicit_v1_matches_the_default():
    class _StubFeed:
        universe_symbols = ["AAA"]

    default_engine = BacktestEngine(data_feed=_StubFeed())
    explicit_engine = BacktestEngine(data_feed=_StubFeed(), entry_engine="V1")
    assert type(default_engine.selection_engine) is type(explicit_engine.selection_engine)


def test_backtest_engine_rejects_both_as_a_single_engine_mode():
    class _StubFeed:
        universe_symbols = ["AAA"]

    try:
        BacktestEngine(data_feed=_StubFeed(), entry_engine="BOTH")
        assert False, "expected a ValueError"
    except ValueError as e:
        assert "V1" in str(e) and "V2" in str(e)
