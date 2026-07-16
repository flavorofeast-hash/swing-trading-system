"""Angel One provider -- wraps the existing broker client behind the
MarketDataProvider interface.

Used for live/current daily updates once the system is running day to
day (it's the same broker connection already used for order
placement), not for deep historical backfill: Angel One's candle API
only reaches back roughly 500 calendar days, which is why
YahooFinanceProvider is used for the multi-year backfill instead.

NOTE: the index tokens below are commonly cited Angel One instrument
tokens for NIFTY 50 / NIFTY BANK on NSE, but have not been verified
against a live scripmaster from this environment (no outbound network
access -- see M1 completion report). Confirm them against Angel One's
official instrument list before depending on get_index_ohlcv.
"""
from datetime import date
import pandas as pd
from src.data.providers.base import MarketDataProvider
from src.data.angel_one_client import AngelOneClient
from src.utils.logger import get_logger

logger = get_logger("angel_one_provider")

# Unverified -- see module docstring.
INDEX_TOKENS = {
    "NIFTY50": "99926000",
    "BANKNIFTY": "99926009",
}


class AngelOneProvider(MarketDataProvider):
    name = "angel_one"

    def __init__(self, client: AngelOneClient = None):
        self.client = client or AngelOneClient()

    def get_stock_ohlcv(self, symbol: str, start: date, end: date) -> pd.DataFrame:
        from config.angel_one_tokens import NSE_TOKENS
        token = NSE_TOKENS.get(symbol.replace(".NS", ""))
        if not token:
            logger.error(f"No Angel One token found for {symbol}")
            return pd.DataFrame()
        df = self.client.get_historical_data(
            symbol_token=token,
            from_date=start.strftime("%Y-%m-%d %H:%M"),
            to_date=end.strftime("%Y-%m-%d %H:%M"),
        )
        if df.empty:
            return df
        if "date" in df.columns:
            df = df.drop(columns=["date"])
        df = df.rename(columns={"timestamp": "date"})
        df["date"] = pd.to_datetime(df["date"]).dt.tz_localize(None).dt.date
        df["symbol"] = symbol.replace(".NS", "")
        return df[["date", "open", "high", "low", "close", "volume", "symbol"]].sort_values("date").reset_index(drop=True)

    def get_index_ohlcv(self, index_name: str, start: date, end: date) -> pd.DataFrame:
        token = INDEX_TOKENS.get(index_name)
        if not token:
            logger.error(f"No Angel One index token mapped for '{index_name}' (only NIFTY50/BANKNIFTY available)")
            return pd.DataFrame()
        df = self.client.get_historical_data(
            symbol_token=token,
            from_date=start.strftime("%Y-%m-%d %H:%M"),
            to_date=end.strftime("%Y-%m-%d %H:%M"),
        )
        if df.empty:
            return df
        if "date" in df.columns:
            df = df.drop(columns=["date"])
        df = df.rename(columns={"timestamp": "date"})
        df["date"] = pd.to_datetime(df["date"]).dt.tz_localize(None).dt.date
        df["index_name"] = index_name
        return df[["date", "open", "high", "low", "close", "volume", "index_name"]].sort_values("date").reset_index(drop=True)

    def health_check(self) -> bool:
        return self.client.login()
