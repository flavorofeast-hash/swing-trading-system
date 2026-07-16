"""Yahoo Finance provider.

Used for deep historical backfill (Angel One's candle API only reaches
back ~500 calendar days) and for index/VIX history, since Yahoo carries
multi-year daily series for NSE-listed symbols and for ^NSEI/^NSEBANK/
^INDIAVIX. Not used for delivery-% or FII/DII data -- Yahoo doesn't
carry either; see NseArchiveProvider (not yet implemented, M1 known
limitation) for that.

NOTE: sector-index tickers below (NIFTYIT, NIFTYAUTO, ...) are commonly
used Yahoo symbols for NSE sector indices but have not been verified
from this environment (no outbound network access to Yahoo is
available in this sandbox -- see M1 completion report). Verify each
one resolves and returns sane data before relying on it; drop any that
don't from SECTOR_INDEX_TICKERS rather than guessing a replacement.
"""
from datetime import date
import pandas as pd
from src.data.providers.base import MarketDataProvider
from src.utils.logger import get_logger

logger = get_logger("yahoo_finance_provider")

CORE_INDEX_TICKERS = {
    "NIFTY50": "^NSEI",
    "BANKNIFTY": "^NSEBANK",
    "INDIAVIX": "^INDIAVIX",
}

# Unverified -- see module docstring.
SECTOR_INDEX_TICKERS = {
    "NIFTYIT": "^CNXIT",
    "NIFTYAUTO": "^CNXAUTO",
    "NIFTYPHARMA": "^CNXPHARMA",
    "NIFTYFMCG": "^CNXFMCG",
    "NIFTYMETAL": "^CNXMETAL",
    "NIFTYREALTY": "^CNXREALTY",
    "NIFTYENERGY": "^CNXENERGY",
}

INDEX_TICKERS = {**CORE_INDEX_TICKERS, **SECTOR_INDEX_TICKERS}


def _normalize(df: pd.DataFrame, name_col: str, name_value: str) -> pd.DataFrame:
    if df is None or df.empty:
        return pd.DataFrame()
    df = df.reset_index()
    df.columns = [str(c).lower().replace(" ", "_") for c in df.columns]
    if "date" not in df.columns:
        for c in df.columns:
            if "date" in c:
                df = df.rename(columns={c: "date"})
                break
    df["date"] = pd.to_datetime(df["date"]).dt.tz_localize(None).dt.date
    df = df.drop(columns=["stock_splits", "dividends"], errors="ignore")
    df[name_col] = name_value
    keep = ["date", "open", "high", "low", "close", "volume", name_col]
    return df[[c for c in keep if c in df.columns]].sort_values("date").reset_index(drop=True)


class YahooFinanceProvider(MarketDataProvider):
    name = "yahoo_finance"

    def get_stock_ohlcv(self, symbol: str, start: date, end: date) -> pd.DataFrame:
        import yfinance as yf
        ticker = symbol if symbol.endswith(".NS") else f"{symbol}.NS"
        try:
            df = yf.Ticker(ticker).history(start=start, end=end, interval="1d")
            return _normalize(df, "symbol", symbol.replace(".NS", ""))
        except Exception as e:
            logger.error(f"Yahoo Finance error fetching {ticker}: {e}")
            return pd.DataFrame()

    def get_index_ohlcv(self, index_name: str, start: date, end: date) -> pd.DataFrame:
        import yfinance as yf
        ticker = INDEX_TICKERS.get(index_name)
        if not ticker:
            logger.error(f"No Yahoo ticker mapped for index '{index_name}'")
            return pd.DataFrame()
        try:
            df = yf.Ticker(ticker).history(start=start, end=end, interval="1d")
            return _normalize(df, "index_name", index_name)
        except Exception as e:
            logger.error(f"Yahoo Finance error fetching index {index_name} ({ticker}): {e}")
            return pd.DataFrame()

    def supports_corporate_actions(self) -> bool:
        return True

    def get_corporate_actions(self, symbol: str, start: date, end: date) -> pd.DataFrame:
        import yfinance as yf
        ticker = symbol if symbol.endswith(".NS") else f"{symbol}.NS"
        try:
            actions = yf.Ticker(ticker).actions
            if actions is None or actions.empty:
                return pd.DataFrame()
            actions = actions.reset_index()
            actions.columns = [str(c).lower() for c in actions.columns]
            actions["date"] = pd.to_datetime(actions["date"]).dt.tz_localize(None).dt.date
            actions = actions[(actions["date"] >= start) & (actions["date"] <= end)]
            rows = []
            for _, r in actions.iterrows():
                if r.get("stock splits", 0):
                    rows.append({"symbol": symbol, "ex_date": r["date"], "action_type": "SPLIT",
                                  "ratio_from": 1, "ratio_to": r["stock splits"], "amount": None})
                if r.get("dividends", 0):
                    rows.append({"symbol": symbol, "ex_date": r["date"], "action_type": "DIVIDEND",
                                  "ratio_from": None, "ratio_to": None, "amount": r["dividends"]})
            return pd.DataFrame(rows)
        except Exception as e:
            logger.error(f"Yahoo Finance error fetching corporate actions for {ticker}: {e}")
            return pd.DataFrame()

    def health_check(self) -> bool:
        import yfinance as yf
        try:
            df = yf.Ticker("^NSEI").history(period="5d")
            return not df.empty
        except Exception as e:
            logger.error(f"Yahoo Finance health check failed: {e}")
            return False
