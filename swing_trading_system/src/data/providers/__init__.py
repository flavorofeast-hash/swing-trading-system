"""Provider-agnostic market data layer (Phase 3, M1).

Strategy, screener, and backtest code must import and depend only on
the MarketDataProvider interface in base.py -- never on a specific
vendor's SDK or client class directly. This is what lets a future data
provider be swapped in without touching strategy logic (M1 objective
6 / Phase 3 design doc, Section 1).
"""
from src.data.providers.base import MarketDataProvider
from src.data.providers.yahoo_finance import YahooFinanceProvider
from src.data.providers.angel_one import AngelOneProvider

__all__ = ["MarketDataProvider", "YahooFinanceProvider", "AngelOneProvider"]
