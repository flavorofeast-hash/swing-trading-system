"""Corporate action adjustment -- splits and bonuses change a stock's
price level overnight in a way that has nothing to do with real
trading performance (a 1:1 bonus halves the price and doubles the
share count; an unadjusted history would show that as a shock -50%
single-day return). This module applies the standard backward
adjustment: every price strictly before the ex-date is scaled by the
split/bonus ratio so the whole series is continuous in adjusted terms.

KNOWN LIMITATION: src.utils.database_models.CorporateAction's table is
real (part of the M1 schema) but currently holds zero rows in this
sandbox -- no network access to source NSE's corporate-action
calendar. This module is fully functional (tested against synthetic
corporate-action rows in tests/backtest/test_corporate_actions.py) but
is, in practice, a documented no-op against the real dataset used for
M4's validation run: none of the 50 NIFTY 50 symbols' backtest windows
are adjusted for a real split/bonus, because none are recorded. Prices
already reflect whatever adjustment (if any) the original data source
applied before this project ingested them; this module does not
attempt to detect or reverse-engineer unrecorded corporate actions.
"""
from dataclasses import dataclass
from datetime import date
from typing import List

import pandas as pd


@dataclass
class CorporateActionRecord:
    symbol: str
    ex_date: date
    action_type: str        # SPLIT or BONUS
    ratio_from: float        # e.g. a 1:5 split -> from=1, to=5
    ratio_to: float

    @property
    def adjustment_factor(self) -> float:
        """Multiply every pre-ex-date price by this factor. A 1:5
        split (ratio_from=1, ratio_to=5) means each old share becomes
        5 new shares at 1/5th the price -- historical prices before
        the split are scaled down by 1/5 so the series is continuous
        in today's share terms."""
        if self.ratio_to <= 0:
            return 1.0
        return self.ratio_from / self.ratio_to


def adjust_for_corporate_actions(df: pd.DataFrame, actions: List[CorporateActionRecord]) -> pd.DataFrame:
    """Applies every action's adjustment_factor to all OHLC prices
    strictly before its ex_date, oldest-action-first so multiple
    actions on the same symbol compound correctly. Volume is scaled by
    the inverse (a split multiplies share count) so turnover
    (price x volume) stays consistent across the adjustment boundary.
    Returns the input unchanged if `actions` is empty -- the documented
    no-op path this project actually exercises today (see module
    docstring)."""
    if df.empty or not actions:
        return df
    out = df.copy()
    for action in sorted(actions, key=lambda a: a.ex_date):
        factor = action.adjustment_factor
        if factor == 1.0:
            continue
        mask = out["date"] < action.ex_date
        for col in ("open", "high", "low", "close"):
            if col in out.columns:
                out.loc[mask, col] = out.loc[mask, col] * factor
        if "volume" in out.columns and factor > 0:
            out.loc[mask, "volume"] = out.loc[mask, "volume"] / factor
    return out
