"""The only new data-loading module M4 adds. It does NOT change how
any signal is generated -- MarketRegimeEngine.evaluate(),
SectorEngine.rank(), and StockSelectionEngine.select() are called with
exactly the inputs they already accept (Dict[str, pd.DataFrame] /
DataFrame), unchanged from M2/M3. What differs from the live-trading
data feeds (RegimeDataFeed, SelectionDataFeed) is only how those inputs
are assembled for a historical run:

  * Real per-symbol OHLCV is loaded ONCE for the whole backtest window
    (a single bulk query) instead of once per (symbol, day) -- a
    performance choice, not a correctness one. Every DataFrame handed
    to an engine is still explicitly sliced to <= as_of before being
    returned (see _slice), so the "never show the engine tomorrow's
    data" invariant holds exactly as it does in the live feeds; the
    engines' own internal slice_to_as_of calls are a second,
    independent enforcement of the same invariant (belt and suspenders,
    matching the look-ahead-bias regression-test pattern already used
    throughout M2/M3).

  * No real NIFTY 50 / BANK NIFTY / sector-index / India VIX history
    exists in this sandbox (index_ohlcv has one placeholder row; no
    network access to backfill it -- see Known Limitations). "nifty",
    "banknifty", and each sector index are therefore built as
    equal-weight proxies from the real constituent closes this project
    does have, clearly labeled BENCHMARK_METHOD in config.py. India
    VIX is left unavailable (empty DataFrame) rather than proxied from
    realized volatility, since a realized-vol number risks being
    mistaken for genuine implied volatility and would change the
    Regime Engine's PANIC/HIGH_VOLATILITY behavior in a misleading
    way -- the engine already degrades gracefully when a dimension is
    unavailable (renormalizing its composite score, penalizing
    confidence), which is the honest way to represent this gap.

  * Breadth / advance-decline / new-high-low / volume-breadth ARE real,
    computed by src.regime.data_feed.RegimeDataFeed directly from the
    real daily_ohlcv table -- reused here unchanged rather than
    re-derived, since that logic is already correct and tested.
"""
from datetime import date, timedelta
from typing import Dict, List

import pandas as pd

from src.backtest import config as bt_config
from src.data.data_ingestion import NIFTY_50_SYMBOLS
from src.data.validation import detect_bad_ohlc, detect_duplicates
from src.regime.data_feed import RegimeDataFeed
from src.selection.config import SYMBOL_SECTOR_MAP
from src.utils.database_models import get_session, DailyOHLCV
from src.utils.logger import get_logger

logger = get_logger("backtest_data_feed")

UNIVERSE_SYMBOLS = [s.replace(".NS", "") for s in NIFTY_50_SYMBOLS]

# Bank stocks within the NIFTY 50 universe -- used to build the
# BANK NIFTY equal-weight proxy. Reuses the same sector label
# ("Bank") already assigned in src/selection/config.py rather than a
# second, independently-maintained list.
_BANK_SYMBOLS = [s for s, sec in SYMBOL_SECTOR_MAP.items() if sec == "Bank"]


def _slice(df: pd.DataFrame, as_of: date) -> pd.DataFrame:
    if df.empty:
        return df
    return df[df["date"] <= as_of].reset_index(drop=True)


def _equal_weight_index(price_frames: Dict[str, pd.DataFrame], base_level: float = 1000.0) -> pd.DataFrame:
    """Builds a synthetic index level series from a set of real
    constituent close-price series: each constituent is normalized to
    its own first available close (so a Rs.3500 stock and a Rs.200
    stock contribute equally, not in proportion to price), the
    normalized values are averaged across whatever constituents have
    data on a given date, and the average is scaled to base_level.
    Volume is summed across constituents (used only for the
    liquidity/participation checks the engines apply to volume series,
    not treated as a real index volume figure)."""
    frames = []
    for sym, df in price_frames.items():
        if df.empty:
            continue
        d = df[["date", "close", "volume"]].copy()
        first_close = d["close"].iloc[0]
        if not first_close or first_close <= 0:
            continue
        d["norm"] = d["close"] / first_close
        d["symbol"] = sym
        frames.append(d)
    if not frames:
        return pd.DataFrame()
    all_df = pd.concat(frames, ignore_index=True)
    agg = all_df.groupby("date").agg(norm_mean=("norm", "mean"), volume=("volume", "sum")).reset_index()
    agg = agg.sort_values("date").reset_index(drop=True)
    agg["close"] = agg["norm_mean"] * base_level
    agg["open"] = agg["close"]
    agg["high"] = agg["close"]
    agg["low"] = agg["close"]
    return agg[["date", "open", "high", "low", "close", "volume"]]


class BacktestDataFeed:
    def __init__(self, universe_symbols: List[str] = None):
        self.universe_symbols = universe_symbols or UNIVERSE_SYMBOLS
        self._raw: Dict[str, pd.DataFrame] = {}
        self._cleaned: Dict[str, pd.DataFrame] = {}
        self._cleaning_log: List[str] = []
        self._nifty_proxy: pd.DataFrame = pd.DataFrame()
        self._banknifty_proxy: pd.DataFrame = pd.DataFrame()
        self._sector_proxies: Dict[str, pd.DataFrame] = {}
        self._regime_feed = RegimeDataFeed(universe_symbols=self.universe_symbols)
        self._breadth_full = pd.DataFrame()
        self._ad_full = pd.DataFrame()
        self._nhnl_full = pd.DataFrame()
        self._vb_full = pd.DataFrame()
        self._loaded = False

    # -----------------------------------------------------------------
    # One-time bulk load + cleaning + proxy construction
    # -----------------------------------------------------------------
    def load(self):
        if self._loaded:
            return
        session = get_session()
        try:
            rows = (session.query(DailyOHLCV)
                    .filter(DailyOHLCV.symbol.in_(self.universe_symbols))
                    .order_by(DailyOHLCV.symbol, DailyOHLCV.date).all())
        finally:
            session.close()

        by_symbol: Dict[str, list] = {s: [] for s in self.universe_symbols}
        for r in rows:
            by_symbol.setdefault(r.symbol, []).append({
                "date": r.date, "open": float(r.open or 0), "high": float(r.high or 0),
                "low": float(r.low or 0), "close": float(r.close or 0), "volume": float(r.volume or 0),
            })

        for sym, recs in by_symbol.items():
            df = pd.DataFrame(recs)
            if df.empty:
                self._raw[sym] = df
                self._cleaned[sym] = df
                continue
            df = df.sort_values("date").reset_index(drop=True)
            self._raw[sym] = df
            self._cleaned[sym] = self._clean(sym, df)

        self._nifty_proxy = _equal_weight_index(self._cleaned)
        bank_frames = {s: self._cleaned[s] for s in _BANK_SYMBOLS if s in self._cleaned}
        self._banknifty_proxy = _equal_weight_index(bank_frames)

        sectors = sorted(set(SYMBOL_SECTOR_MAP.values()))
        for sector in sectors:
            members = [s for s, sec in SYMBOL_SECTOR_MAP.items() if sec == sector and s in self._cleaned]
            frames = {s: self._cleaned[s] for s in members}
            proxy = _equal_weight_index(frames)
            if not proxy.empty:
                self._sector_proxies[sector] = proxy

        # Breadth/advance-decline/new-high-low/volume-breadth computed
        # ONCE for the whole dataset here, rather than once per
        # backtest day: RegimeDataFeed.compute_universe_stats()
        # already returns "every date in the loaded window that has
        # data, not just as_of" (see its own docstring), so a single
        # call with as_of = the last date and a lookback covering the
        # entire dataset yields the same per-date values a live daily
        # job would get calling it fresh every morning -- this is a
        # performance optimization of the adapter layer only (identical
        # to the same reasoning behind _slice/session_row above), not
        # a change to RegimeDataFeed's own aggregation logic, which is
        # reused completely unchanged.
        all_dates = self.trading_dates_unchecked()
        if all_dates:
            lookback = (all_dates[-1] - all_dates[0]).days + 30
            self._breadth_full, self._ad_full, self._nhnl_full, self._vb_full = \
                self._regime_feed.compute_universe_stats(all_dates[-1], lookback_days=lookback)

        self._loaded = True
        logger.info(f"BacktestDataFeed loaded {len(self._cleaned)} symbols, "
                    f"{sum(len(v) for v in self._cleaned.values())} sessions total; "
                    f"{len(self._cleaning_log)} data-quality issues cleaned")

    def trading_dates_unchecked(self) -> List[date]:
        """Same as trading_dates() but callable from inside load()
        itself (trading_dates() calls load(), which would recurse)."""
        all_dates = set()
        for df in self._cleaned.values():
            if not df.empty:
                all_dates.update(df["date"].tolist())
        return sorted(all_dates)

    def _clean(self, symbol: str, df: pd.DataFrame) -> pd.DataFrame:
        """Drops sessions that are data artifacts (degenerate flat OHLC
        with zero volume -- a halt/no-quote placeholder, not a real
        trading session), and logs (via src.data.validation's existing
        detectors, reused rather than re-implemented) duplicate rows
        and other bad-OHLC anomalies for visibility even where they
        aren't automatically dropped."""
        dupes = detect_duplicates(df, key_cols=["date"])
        if not dupes.empty:
            self._cleaning_log.append(f"{symbol}: {len(dupes)} duplicate-date row(s) detected (kept, flagged)")
        bad = detect_bad_ohlc(df)
        if not bad.empty:
            self._cleaning_log.append(f"{symbol}: {len(bad)} session(s) with high<low or non-positive OHLC (kept, flagged)")

        if bt_config.DROP_FLAT_ZERO_VOLUME_SESSIONS:
            flat_zero = (df["open"] == df["high"]) & (df["high"] == df["low"]) & (df["low"] == df["close"]) & (df["volume"] == 0)
            n = int(flat_zero.sum())
            if n:
                self._cleaning_log.append(f"{symbol}: dropped {n} flat-OHLC zero-volume placeholder session(s)")
                df = df[~flat_zero].reset_index(drop=True)
        return df

    @property
    def cleaning_log(self) -> List[str]:
        return list(self._cleaning_log)

    # -----------------------------------------------------------------
    # Trading calendar
    # -----------------------------------------------------------------
    def trading_dates(self) -> List[date]:
        self.load()
        return self.trading_dates_unchecked()

    # -----------------------------------------------------------------
    # Per-engine snapshot builders -- every one slices to <= as_of
    # before returning, independent of the engines' own internal
    # slicing.
    # -----------------------------------------------------------------
    def universe_snapshot(self, as_of: date) -> Dict[str, pd.DataFrame]:
        self.load()
        return {sym: _slice(df, as_of) for sym, df in self._cleaned.items()}

    def benchmark_snapshot(self, as_of: date) -> pd.DataFrame:
        self.load()
        return _slice(self._nifty_proxy, as_of)

    def sector_index_snapshot(self, as_of: date) -> Dict[str, pd.DataFrame]:
        self.load()
        return {sector: _slice(df, as_of) for sector, df in self._sector_proxies.items()}

    def session_row(self, symbol: str, as_of: date):
        """The exact single-day OHLCV row for `symbol` on `as_of`, or
        None if that symbol has no session that day (a listing gap or
        a genuine market holiday not shared by every constituent).
        Used only for execution fills (today's own price IS known once
        today happens -- this is not a look-ahead read), never for
        signal generation."""
        self.load()
        df = self._cleaned.get(symbol)
        if df is None or df.empty:
            return None
        row = df[df["date"] == as_of]
        if row.empty:
            return None
        return row.iloc[-1].to_dict()

    def regime_engine_input(self, as_of: date) -> Dict[str, pd.DataFrame]:
        """Builds MarketRegimeEngine.evaluate()'s `data` dict. Breadth/
        advance-decline/new-high-low/volume-breadth are real, computed
        once for the whole dataset by RegimeDataFeed straight from
        daily_ohlcv (see load()) and sliced to <= as_of here;
        nifty/banknifty are the equal-weight proxies; vix is
        intentionally empty (see module docstring)."""
        self.load()
        return {
            "nifty": _slice(self._nifty_proxy, as_of),
            "banknifty": _slice(self._banknifty_proxy, as_of),
            "vix": pd.DataFrame(),
            "breadth": _slice(self._breadth_full, as_of),
            "advance_decline": _slice(self._ad_full, as_of),
            "new_high_low": _slice(self._nhnl_full, as_of),
            "volume_breadth": _slice(self._vb_full, as_of),
        }
