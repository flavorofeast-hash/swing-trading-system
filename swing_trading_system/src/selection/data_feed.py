"""The only module in src/selection/ that touches the database.
Loads per-symbol OHLCV for a universe of stocks and the NIFTY 50
benchmark series, never including a row dated after as_of.

Delegates the benchmark load to RegimeDataFeed.load_index rather than
re-implementing it -- selection depending on regime is the intended
direction, so reusing its (already correct, already tested) DB access
is preferred over a third copy of the same query.
"""
from datetime import date, timedelta
from typing import Dict, List
import pandas as pd

from src.utils.database_models import get_session, DailyOHLCV
from src.regime.data_feed import RegimeDataFeed
from src.utils.logger import get_logger

logger = get_logger("selection_data_feed")

# 252 trading days (~1 calendar year) for 52-week high/low, plus a
# generous buffer for weekends/holidays and the EMA200/history-depth
# requirements in src/selection/config.py.
STOCK_LOOKBACK_CALENDAR_DAYS = 450


class SelectionDataFeed:
    def __init__(self):
        self._regime_feed = RegimeDataFeed()

    def load_stock(self, symbol: str, as_of: date, lookback_days: int = STOCK_LOOKBACK_CALENDAR_DAYS) -> pd.DataFrame:
        session = get_session()
        try:
            start = as_of - timedelta(days=lookback_days)
            rows = (session.query(DailyOHLCV)
                    .filter(DailyOHLCV.symbol == symbol, DailyOHLCV.date >= start, DailyOHLCV.date <= as_of)
                    .order_by(DailyOHLCV.date).all())
        finally:
            session.close()
        if not rows:
            return pd.DataFrame()
        return pd.DataFrame([{
            "date": r.date, "open": float(r.open or 0), "high": float(r.high or 0),
            "low": float(r.low or 0), "close": float(r.close or 0), "volume": float(r.volume or 0),
        } for r in rows])

    def load_universe(self, symbols: List[str], as_of: date,
                       lookback_days: int = STOCK_LOOKBACK_CALENDAR_DAYS) -> Dict[str, pd.DataFrame]:
        return {symbol: self.load_stock(symbol, as_of, lookback_days) for symbol in symbols}

    def load_benchmark(self, as_of: date, lookback_days: int = STOCK_LOOKBACK_CALENDAR_DAYS) -> pd.DataFrame:
        return self._regime_feed.load_index("NIFTY50", as_of, lookback_days)
