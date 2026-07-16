"""Provider abstraction tests -- no real network calls. Confirms every
concrete provider satisfies the MarketDataProvider interface and that
strategy-side code can depend on the interface alone."""
from datetime import date
import pandas as pd
import pytest


def test_providers_implement_the_abstract_interface():
    from src.data.providers import MarketDataProvider, YahooFinanceProvider, AngelOneProvider
    assert issubclass(YahooFinanceProvider, MarketDataProvider)
    assert issubclass(AngelOneProvider, MarketDataProvider)


def test_base_class_cannot_be_instantiated_directly():
    from src.data.providers import MarketDataProvider
    with pytest.raises(TypeError):
        MarketDataProvider()


def test_yahoo_provider_get_stock_ohlcv_uses_mocked_yfinance(monkeypatch):
    from src.data.providers.yahoo_finance import YahooFinanceProvider

    class FakeTicker:
        def history(self, start=None, end=None, interval=None, period=None):
            idx = pd.date_range("2024-01-01", periods=3, freq="D", name="Date")
            return pd.DataFrame({
                "Open": [100, 101, 102], "High": [102, 103, 104],
                "Low": [99, 100, 101], "Close": [101, 102, 103],
                "Volume": [1000, 1100, 1200],
                "Stock Splits": [0, 0, 0], "Dividends": [0, 0, 0],
            }, index=idx)

    import types
    fake_yf = types.SimpleNamespace(Ticker=lambda symbol: FakeTicker())
    monkeypatch.setitem(__import__("sys").modules, "yfinance", fake_yf)

    provider = YahooFinanceProvider()
    df = provider.get_stock_ohlcv("RELIANCE.NS", date(2024, 1, 1), date(2024, 1, 3))
    assert list(df.columns) == ["date", "open", "high", "low", "close", "volume", "symbol"]
    assert len(df) == 3
    assert (df["symbol"] == "RELIANCE").all()


def test_yahoo_provider_returns_empty_df_on_provider_error(monkeypatch):
    from src.data.providers.yahoo_finance import YahooFinanceProvider

    class FailingTicker:
        def history(self, **kwargs):
            raise ConnectionError("blocked")

    import types
    fake_yf = types.SimpleNamespace(Ticker=lambda symbol: FailingTicker())
    monkeypatch.setitem(__import__("sys").modules, "yfinance", fake_yf)

    provider = YahooFinanceProvider()
    df = provider.get_stock_ohlcv("RELIANCE.NS", date(2024, 1, 1), date(2024, 1, 3))
    assert df.empty  # never raises -- callers can rely on an empty frame, not a crash


def test_index_ohlcv_unknown_index_returns_empty_without_network(monkeypatch):
    from src.data.providers.yahoo_finance import YahooFinanceProvider
    provider = YahooFinanceProvider()
    df = provider.get_index_ohlcv("NOT_A_REAL_INDEX", date(2024, 1, 1), date(2024, 1, 3))
    assert df.empty
