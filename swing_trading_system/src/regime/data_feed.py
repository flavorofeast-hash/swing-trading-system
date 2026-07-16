"""The only module in src/regime/ that touches the database.

Everything else in this package (indicators.py, engine.py,
sector_engine.py) is a pure function of DataFrames handed to it -- this
module is responsible for building those DataFrames correctly, which
mainly means: never include a row dated after `as_of` (M2's explicit
no-look-ahead-bias requirement), and compute breadth/advance-decline/
new-high-low/volume-breadth from daily_ohlcv on the fly, since the
dedicated market_breadth/fii_dii_activity tables have no populated feed
yet (M1 known limitation).
"""
from datetime import date, timedelta
from typing import Dict, List
import pandas as pd

from src.utils.database_models import get_session, DailyOHLCV, IndexOHLCV
from src.utils.logger import get_logger

logger = get_logger("regime_data_feed")

# 252 trading days (~1 calendar year) for 52-week high/low, plus buffer
# for weekends/holidays -- comfortably covered by 400 calendar days.
UNIVERSE_STATS_LOOKBACK_CALENDAR_DAYS = 400


class RegimeDataFeed:
    def __init__(self, universe_symbols: List[str] = None):
        from src.data.data_ingestion import NIFTY_50_SYMBOLS
        self.universe_symbols = universe_symbols or [s.replace(".NS", "") for s in NIFTY_50_SYMBOLS]

    def load_index(self, index_name: str, as_of: date, lookback_days: int = 400) -> pd.DataFrame:
        session = get_session()
        try:
            start = as_of - timedelta(days=lookback_days)
            rows = (session.query(IndexOHLCV)
                    .filter(IndexOHLCV.index_name == index_name,
                            IndexOHLCV.date >= start, IndexOHLCV.date <= as_of)
                    .order_by(IndexOHLCV.date).all())
        finally:
            session.close()
        if not rows:
            return pd.DataFrame()
        return pd.DataFrame([{
            "date": r.date, "open": float(r.open or 0), "high": float(r.high or 0),
            "low": float(r.low or 0), "close": float(r.close or 0),
            "volume": float(r.volume or 0),
        } for r in rows])

    def load_universe_daily(self, as_of: date, lookback_days: int = UNIVERSE_STATS_LOOKBACK_CALENDAR_DAYS) -> pd.DataFrame:
        session = get_session()
        try:
            start = as_of - timedelta(days=lookback_days)
            rows = (session.query(DailyOHLCV)
                    .filter(DailyOHLCV.symbol.in_(self.universe_symbols),
                            DailyOHLCV.date >= start, DailyOHLCV.date <= as_of)
                    .order_by(DailyOHLCV.symbol, DailyOHLCV.date).all())
        finally:
            session.close()
        if not rows:
            return pd.DataFrame()
        return pd.DataFrame([{
            "symbol": r.symbol, "date": r.date, "close": float(r.close or 0),
            "volume": float(r.volume or 0),
        } for r in rows])

    def compute_universe_stats(self, as_of: date, lookback_days: int = UNIVERSE_STATS_LOOKBACK_CALENDAR_DAYS):
        """Returns (breadth_df, advance_decline_df, new_high_low_df,
        volume_breadth_df), each covering every date in the loaded
        window that has data -- not just as_of -- so the regime
        engine's history-based overlays (Distribution/Accumulation) can
        look back without a second database round-trip per day."""
        raw = self.load_universe_daily(as_of, lookback_days)
        if raw.empty:
            empty = pd.DataFrame()
            return empty, empty, empty, empty

        per_symbol = []
        for symbol, g in raw.groupby("symbol"):
            g = g.sort_values("date").reset_index(drop=True)
            g["ema50"] = g["close"].ewm(span=50, adjust=False).mean()
            g["ema200"] = g["close"].ewm(span=200, adjust=False).mean()
            g["rolling_high_252"] = g["close"].rolling(252, min_periods=50).max()
            g["rolling_low_252"] = g["close"].rolling(252, min_periods=50).min()
            g["prev_close"] = g["close"].shift(1)
            per_symbol.append(g)
        all_df = pd.concat(per_symbol, ignore_index=True)

        def agg_for_date(sub: pd.DataFrame) -> pd.Series:
            sub = sub.dropna(subset=["prev_close"])
            advances = int((sub["close"] > sub["prev_close"]).sum())
            declines = int((sub["close"] < sub["prev_close"]).sum())
            has_ma = sub.dropna(subset=["ema50", "ema200"])
            pct_50 = 100 * (has_ma["close"] > has_ma["ema50"]).mean() if len(has_ma) else float("nan")
            pct_200 = 100 * (has_ma["close"] > has_ma["ema200"]).mean() if len(has_ma) else float("nan")
            has_roll = sub.dropna(subset=["rolling_high_252", "rolling_low_252"])
            new_highs = int((has_roll["close"] >= has_roll["rolling_high_252"]).sum())
            new_lows = int((has_roll["close"] <= has_roll["rolling_low_252"]).sum())
            adv_vol = float(sub.loc[sub["close"] > sub["prev_close"], "volume"].sum())
            dec_vol = float(sub.loc[sub["close"] < sub["prev_close"], "volume"].sum())
            return pd.Series({
                "advances": advances, "declines": declines,
                "pct_above_50dma": pct_50, "pct_above_200dma": pct_200,
                "new_highs": new_highs, "new_lows": new_lows,
                "advancing_volume": adv_vol, "declining_volume": dec_vol,
            })

        daily_stats = all_df.groupby("date").apply(agg_for_date).reset_index()
        breadth_df = daily_stats[["date", "pct_above_50dma", "pct_above_200dma"]].dropna()
        ad_df = daily_stats[["date", "advances", "declines"]]
        nhnl_df = daily_stats[["date", "new_highs", "new_lows"]]
        vb_df = daily_stats[["date", "advancing_volume", "declining_volume"]]
        return breadth_df, ad_df, nhnl_df, vb_df

    def build_engine_input(self, as_of: date) -> Dict[str, pd.DataFrame]:
        """Everything MarketRegimeEngine.evaluate() needs for one date."""
        breadth_df, ad_df, nhnl_df, vb_df = self.compute_universe_stats(as_of)
        return {
            "nifty": self.load_index("NIFTY50", as_of),
            "banknifty": self.load_index("BANKNIFTY", as_of),
            "vix": self.load_index("INDIAVIX", as_of),
            "breadth": breadth_df,
            "advance_decline": ad_df,
            "new_high_low": nhnl_df,
            "volume_breadth": vb_df,
        }
