"""Configurable stock universe resolution and exclusion, per the M3
mandate: Nifty 50 / Next 50 / 100 / 200 / 500 / custom watchlists, with
illiquid / operator-driven / low-volume / suspended / insufficient-
history stocks excluded before any filter-pipeline stage runs.

Pure functions over DataFrames the caller has already sliced to
date <= as_of -- this module never queries a clock or the database
itself (see src/selection/data_feed.py for the one module that does).
"""
from dataclasses import dataclass, field
from datetime import date, timedelta
from typing import Dict, List, Optional
import pandas as pd

from src.selection import config


@dataclass
class UniverseResult:
    universe_name: str
    included: List[str] = field(default_factory=list)
    excluded: Dict[str, str] = field(default_factory=dict)  # symbol -> reason
    warnings: List[str] = field(default_factory=list)


def _is_suspended(df: pd.DataFrame, as_of: date) -> Optional[str]:
    last_date = df["date"].iloc[-1]
    if (as_of - last_date).days > config.SUSPENSION_STALE_DATA_DAYS:
        return f"No trading data in the last {(as_of - last_date).days} days (stale/possibly suspended)"
    recent = df.tail(config.SUSPENSION_ZERO_VOLUME_LOOKBACK)
    zero_vol_days = int((recent["volume"] <= 0).sum())
    if zero_vol_days >= config.SUSPENSION_MAX_ZERO_VOLUME_DAYS:
        return f"{zero_vol_days} zero-volume sessions in the last {config.SUSPENSION_ZERO_VOLUME_LOOKBACK} (possibly suspended)"
    return None


class UniverseBuilder:
    """Resolves a named universe (or a custom watchlist) down to the
    stocks that pass the objective, data-driven exclusion rules.
    Operator-driven / surveillance exclusion is a manually-curated list
    (config.EXCLUDED_SYMBOLS_MANUAL) rather than a fabricated
    heuristic -- see config.py's comment for why."""

    def build(self, universe_name: str, as_of: date, stock_data: Dict[str, pd.DataFrame],
              custom_symbols: Optional[List[str]] = None) -> UniverseResult:
        if universe_name not in config.VALID_UNIVERSE_NAMES:
            return UniverseResult(universe_name, warnings=[
                f"'{universe_name}' is not a recognized universe name "
                f"(valid: {config.VALID_UNIVERSE_NAMES})"])

        if universe_name == "CUSTOM":
            base_symbols = list(custom_symbols or [])
            if not base_symbols:
                return UniverseResult(universe_name, warnings=["CUSTOM universe requested but no symbols provided"])
        else:
            base_symbols = list(config.UNIVERSE_MEMBERSHIP.get(universe_name, []))
            if not base_symbols:
                return UniverseResult(universe_name, warnings=[
                    f"No verified constituent list for {universe_name} yet -- see M3 Known Limitations. "
                    f"Returning an empty universe rather than a guessed one."])

        result = UniverseResult(universe_name)
        for symbol in base_symbols:
            if symbol in config.EXCLUDED_SYMBOLS_MANUAL:
                result.excluded[symbol] = "On the manually-curated operator-driven/surveillance exclude list"
                continue

            df = stock_data.get(symbol)
            if df is None or df.empty:
                result.excluded[symbol] = "No price data available"
                continue

            df = df[df["date"] <= as_of].sort_values("date").reset_index(drop=True)
            if df.empty:
                result.excluded[symbol] = "No price data available on or before as_of"
                continue

            if len(df) < config.MIN_HISTORY_DAYS:
                result.excluded[symbol] = f"Insufficient historical data ({len(df)} rows, need {config.MIN_HISTORY_DAYS})"
                continue

            suspension_reason = _is_suspended(df, as_of)
            if suspension_reason:
                result.excluded[symbol] = suspension_reason
                continue

            # Note: the quantitative liquidity bar (turnover, min price) is
            # deliberately NOT applied here -- it is Stage 3 of the filter
            # pipeline (src/selection/filters.py::liquidity_filter), reported
            # per-stock as an explicit, explainable rejection rather than a
            # stock silently never appearing in the universe. This function
            # only excludes stocks it's structurally impossible to evaluate
            # at all (no data, not enough history, suspended, or manually
            # flagged) -- see the M3 design doc, Section 2.
            result.included.append(symbol)

        return result
