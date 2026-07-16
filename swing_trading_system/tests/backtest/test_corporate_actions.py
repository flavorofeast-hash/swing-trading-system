"""Corporate action adjustment tests. The real corporate_actions table
has zero rows in this sandbox (see the module's own docstring), so
this suite exercises the adjustment math against synthetic
CorporateActionRecord rows -- the only way this logic can be verified
at all until real split/bonus data is available."""
from datetime import date

import pandas as pd
import pytest

from src.backtest.corporate_actions import CorporateActionRecord, adjust_for_corporate_actions


def _df():
    return pd.DataFrame({
        "date": [date(2024, 1, 1), date(2024, 1, 2), date(2024, 1, 3), date(2024, 1, 4)],
        "open": [100.0, 102.0, 105.0, 108.0],
        "high": [101.0, 103.0, 106.0, 109.0],
        "low": [99.0, 101.0, 104.0, 107.0],
        "close": [100.5, 102.5, 105.5, 108.5],
        "volume": [1000.0, 1000.0, 1000.0, 1000.0],
    })


def test_no_actions_returns_input_unchanged():
    df = _df()
    out = adjust_for_corporate_actions(df, [])
    pd.testing.assert_frame_equal(out, df)


def test_empty_dataframe_returns_unchanged():
    df = pd.DataFrame()
    out = adjust_for_corporate_actions(df, [CorporateActionRecord("TEST", date(2024, 1, 3), "SPLIT", 1, 5)])
    assert out.empty


def test_split_adjustment_factor():
    # A 1:5 split -- 1 old share becomes 5 new shares at 1/5th the price.
    rec = CorporateActionRecord(symbol="TEST", ex_date=date(2024, 1, 1), action_type="SPLIT", ratio_from=1, ratio_to=5)
    assert rec.adjustment_factor == pytest.approx(0.2)


def test_bonus_1_1_halves_pre_ex_date_prices():
    # A 1:1 bonus doubles share count -> pre-ex-date prices scaled by 0.5.
    rec = CorporateActionRecord(symbol="TEST", ex_date=date(2024, 1, 3), action_type="BONUS", ratio_from=1, ratio_to=2)
    df = _df()
    out = adjust_for_corporate_actions(df, [rec])
    pre_mask = out["date"] < date(2024, 1, 3)
    post_mask = ~pre_mask
    orig = _df()
    for col in ("open", "high", "low", "close"):
        assert out.loc[pre_mask, col].tolist() == pytest.approx((orig.loc[pre_mask, col] * 0.5).tolist())
        assert out.loc[post_mask, col].tolist() == pytest.approx(orig.loc[post_mask, col].tolist())


def test_volume_scaled_by_inverse_of_price_factor():
    rec = CorporateActionRecord(symbol="TEST", ex_date=date(2024, 1, 3), action_type="BONUS", ratio_from=1, ratio_to=2)
    df = _df()
    out = adjust_for_corporate_actions(df, [rec])
    pre_mask = out["date"] < date(2024, 1, 3)
    orig = _df()
    # factor = 0.5 -> volume divided by 0.5 -> doubled.
    assert out.loc[pre_mask, "volume"].tolist() == pytest.approx((orig.loc[pre_mask, "volume"] / 0.5).tolist())


def test_post_ex_date_prices_untouched():
    rec = CorporateActionRecord(symbol="TEST", ex_date=date(2024, 1, 3), action_type="SPLIT", ratio_from=1, ratio_to=2)
    df = _df()
    out = adjust_for_corporate_actions(df, [rec])
    on_or_after = out["date"] >= date(2024, 1, 3)
    orig = _df()
    for col in ("open", "high", "low", "close", "volume"):
        assert out.loc[on_or_after, col].tolist() == pytest.approx(orig.loc[on_or_after, col].tolist())


def test_multiple_actions_compound_oldest_first():
    # Two 1:2 bonuses (ex-dates 2024-01-02 and 2024-01-03) compound to a
    # combined 0.25 factor for the very first row (before both ex-dates).
    rec1 = CorporateActionRecord(symbol="TEST", ex_date=date(2024, 1, 2), action_type="BONUS", ratio_from=1, ratio_to=2)
    rec2 = CorporateActionRecord(symbol="TEST", ex_date=date(2024, 1, 3), action_type="BONUS", ratio_from=1, ratio_to=2)
    df = _df()
    out = adjust_for_corporate_actions(df, [rec2, rec1])  # deliberately out of order
    orig = _df()
    first_row_orig_close = orig["close"].iloc[0]
    first_row_out_close = out["close"].iloc[0]
    assert first_row_out_close == pytest.approx(first_row_orig_close * 0.5 * 0.5)


def test_adjustment_factor_defaults_to_one_when_ratio_to_is_zero():
    rec = CorporateActionRecord(symbol="TEST", ex_date=date(2024, 1, 1), action_type="SPLIT", ratio_from=1, ratio_to=0)
    assert rec.adjustment_factor == 1.0
