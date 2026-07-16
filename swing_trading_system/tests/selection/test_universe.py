import pandas as pd
from tests.selection.scenario_helpers import dates, strong_candidate_df
from src.selection import config
from src.selection.universe import UniverseBuilder


def test_nifty_50_universe_includes_stocks_with_sufficient_history():
    d = dates(260)
    as_of = d[-1].date()
    stock_data = {"RELIANCE": strong_candidate_df(d, start_price=2500, seed=11)}
    result = UniverseBuilder().build("NIFTY_50", as_of, {**stock_data, "RELIANCE": stock_data["RELIANCE"]},
                                      custom_symbols=None)
    # RELIANCE is real NIFTY_50 membership; not present in stock_data for
    # every other symbol, so those get excluded for missing data, but the
    # one we supplied should be included.
    assert "RELIANCE" in result.included
    assert result.excluded  # every other real NIFTY 50 symbol has no data supplied


def test_unpopulated_universe_returns_empty_with_warning_not_silently():
    d = dates(260)
    as_of = d[-1].date()
    result = UniverseBuilder().build("NIFTY_500", as_of, {})
    assert result.included == []
    assert any("No verified constituent list" in w for w in result.warnings)


def test_custom_universe_with_no_symbols_warns():
    d = dates(260)
    result = UniverseBuilder().build("CUSTOM", d[-1].date(), {}, custom_symbols=[])
    assert result.included == []
    assert any("no symbols" in w for w in result.warnings)


def test_invalid_universe_name_warns():
    d = dates(260)
    result = UniverseBuilder().build("NOT_A_REAL_UNIVERSE", d[-1].date(), {})
    assert result.included == []
    assert any("not a recognized" in w for w in result.warnings)


def test_insufficient_history_is_excluded_with_reason():
    d = dates(50)  # well short of MIN_HISTORY_DAYS
    as_of = d[-1].date()
    stock_data = {"XYZ": strong_candidate_df(d, start_price=500, seed=2)}
    result = UniverseBuilder().build("CUSTOM", as_of, stock_data, custom_symbols=["XYZ"])
    assert "XYZ" not in result.included
    assert "Insufficient historical data" in result.excluded["XYZ"]


def test_missing_data_is_excluded_with_reason():
    d = dates(260)
    result = UniverseBuilder().build("CUSTOM", d[-1].date(), {}, custom_symbols=["NODATA"])
    assert result.excluded["NODATA"] == "No price data available"


def test_suspended_stock_is_excluded():
    d = dates(260)
    as_of = d[-1].date()
    df = strong_candidate_df(d, start_price=500, seed=3)
    # Simulate a suspension: the last several sessions have zero volume.
    df.loc[df.index[-5:], "volume"] = 0
    result = UniverseBuilder().build("CUSTOM", as_of, {"SUSP": df}, custom_symbols=["SUSP"])
    assert "SUSP" not in result.included
    assert "suspended" in result.excluded["SUSP"].lower()


def test_manually_excluded_symbol_is_excluded():
    d = dates(260)
    as_of = d[-1].date()
    df = strong_candidate_df(d, start_price=500, seed=4)
    config.EXCLUDED_SYMBOLS_MANUAL.add("BADCO")
    try:
        result = UniverseBuilder().build("CUSTOM", as_of, {"BADCO": df}, custom_symbols=["BADCO"])
        assert "BADCO" not in result.included
        assert "surveillance" in result.excluded["BADCO"]
    finally:
        config.EXCLUDED_SYMBOLS_MANUAL.discard("BADCO")


def test_stale_data_beyond_as_of_is_excluded():
    d = dates(260)
    as_of = d[-1].date() + pd.Timedelta(days=30)  # far beyond the data's last date
    df = strong_candidate_df(d, start_price=500, seed=5)
    result = UniverseBuilder().build("CUSTOM", as_of, {"STALE": df}, custom_symbols=["STALE"])
    assert "STALE" not in result.included
    assert "stale" in result.excluded["STALE"].lower() or "No trading data" in result.excluded["STALE"]
