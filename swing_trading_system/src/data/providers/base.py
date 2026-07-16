"""Abstract market data provider interface.

Every concrete provider (YahooFinanceProvider, AngelOneProvider, and
any future one) must return data in this exact shape, so nothing
downstream (ingestion, indicators, screeners, backtest) needs to know
which vendor supplied a given row.
"""
from abc import ABC, abstractmethod
from datetime import date
import pandas as pd

OHLCV_COLUMNS = ["date", "open", "high", "low", "close", "volume"]


class MarketDataProvider(ABC):
    name: str = "unknown"

    @abstractmethod
    def get_stock_ohlcv(self, symbol: str, start: date, end: date) -> pd.DataFrame:
        """Daily OHLCV for one equity symbol. Must return a DataFrame
        with at least OHLCV_COLUMNS plus a 'symbol' column, sorted
        ascending by date. Return an empty DataFrame (not None, not an
        exception) if no data is available for the requested range."""
        raise NotImplementedError

    @abstractmethod
    def get_index_ohlcv(self, index_name: str, start: date, end: date) -> pd.DataFrame:
        """Daily OHLCV for an index (NIFTY50, BANKNIFTY, INDIAVIX, or a
        sector index). Same column contract as get_stock_ohlcv, with an
        'index_name' column instead of 'symbol'. Volume may be 0/NaN
        for indices that don't have one (e.g. India VIX)."""
        raise NotImplementedError

    def supports_delivery(self) -> bool:
        return False

    def get_delivery(self, symbol: str, start: date, end: date) -> pd.DataFrame:
        raise NotImplementedError(f"{self.name} does not provide delivery-% data")

    def supports_corporate_actions(self) -> bool:
        return False

    def get_corporate_actions(self, symbol: str, start: date, end: date) -> pd.DataFrame:
        raise NotImplementedError(f"{self.name} does not provide corporate action data")

    def health_check(self) -> bool:
        """Cheap connectivity check. Concrete providers should override
        this with a lightweight real call; the reliability layer (M6)
        uses it before relying on a provider for a live run."""
        return True
