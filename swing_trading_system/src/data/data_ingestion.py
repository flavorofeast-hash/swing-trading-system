import sys
from pathlib import Path
sys.path.insert(0, str(Path(__file__).parent.parent.parent))
import pandas as pd
from typing import List, Optional
import time
from datetime import date, datetime, timedelta
from config.settings import RAW_DATA_DIR, UNIVERSE_FILTERS
from src.utils.database_models import DailyOHLCV, IndexOHLCV, get_session
from src.utils.logger import get_logger
from src.data.providers import MarketDataProvider, YahooFinanceProvider, AngelOneProvider
from src.data.validation import validate_symbol_ohlcv, log_issues, detect_bad_ohlc

logger = get_logger("data_ingestion")

# NOTE (M1 known limitation): this is today's NIFTY 50 membership, applied
# retroactively for backfill. That is a survivorship-bias assumption --
# see the Phase 1 audit and the Phase 3 design doc, Section 11. Fixing
# it requires point-in-time index-constituent history, which is a
# separate data-sourcing task, not resolved in M1.
NIFTY_50_SYMBOLS = [
    "RELIANCE.NS", "TCS.NS", "HDFCBANK.NS", "ICICIBANK.NS", "INFY.NS",
    "HINDUNILVR.NS", "ITC.NS", "SBIN.NS", "BHARTIARTL.NS", "KOTAKBANK.NS",
    "LT.NS", "HCLTECH.NS", "BAJFINANCE.NS", "AXISBANK.NS", "ASIANPAINT.NS",
    "MARUTI.NS", "SUNPHARMA.NS", "TITAN.NS", "ULTRACEMCO.NS", "NESTLEIND.NS",
    "WIPRO.NS", "M&M.NS", "POWERGRID.NS", "NTPC.NS", "ADANIENT.NS",
    "ADANIPORTS.NS", "COALINDIA.NS", "TATAMOTORS.NS", "BAJAJFINSV.NS", "TECHM.NS",
    "ONGC.NS", "HINDALCO.NS", "GRASIM.NS", "JSWSTEEL.NS", "CIPLA.NS",
    "DRREDDY.NS", "BRITANNIA.NS", "SHRIRAMFIN.NS", "APOLLOHOSP.NS", "TATASTEEL.NS",
    "EICHERMOT.NS", "HEROMOTOCO.NS", "TATACONSUM.NS", "SBILIFE.NS", "HDFCLIFE.NS",
    "BAJAJ-AUTO.NS", "INDUSINDBK.NS", "UPL.NS", "DIVISLAB.NS", "BPCL.NS"
]

INDEX_NAMES = ["NIFTY50", "BANKNIFTY", "INDIAVIX"]


class DataIngestion:
    def __init__(self, live_provider: MarketDataProvider = None,
                 backfill_provider: MarketDataProvider = None):
        # Angel One for day-to-day live updates (same broker session
        # already used for order placement); Yahoo Finance for deep
        # historical backfill, since Angel One's candle API only
        # reaches back ~500 calendar days. This split is exactly what
        # the provider abstraction (src/data/providers/) exists for --
        # swap either one without touching this class's callers.
        self.live_provider = live_provider or AngelOneProvider()
        self.backfill_provider = backfill_provider or YahooFinanceProvider()
        self.nifty_50_symbols = NIFTY_50_SYMBOLS

    # ---------------------------------------------------------------
    # Upsert -- fixes the Phase 1 audit finding that session.merge() on
    # a record with no primary key set silently inserted a new row
    # every run instead of updating the existing (symbol, date) row.
    # The real database was found to hold ~4 duplicate copies of most
    # (symbol, date) pairs as a direct result (81,828 rows for what
    # should have been at most 25,000). This delete-then-insert pattern
    # for the exact keys being written is race-free for a single daily
    # batch job and correct regardless of how many times it's re-run.
    # ---------------------------------------------------------------
    def save_ohlcv(self, df: pd.DataFrame, source: str = None):
        if df.empty:
            return
        session = get_session()
        try:
            for symbol, group in df.groupby("symbol"):
                dates = group["date"].tolist()
                session.query(DailyOHLCV).filter(
                    DailyOHLCV.symbol == symbol, DailyOHLCV.date.in_(dates)
                ).delete(synchronize_session=False)
                for _, row in group.iterrows():
                    session.add(DailyOHLCV(
                        symbol=row["symbol"], date=row["date"],
                        open=row.get("open"), high=row.get("high"),
                        low=row.get("low"), close=row.get("close"),
                        volume=row.get("volume"), source=source or self.live_provider.name,
                    ))
            session.commit()
            logger.info(f"Saved {len(df)} records ({df['symbol'].nunique()} symbol(s))")
        except Exception as e:
            session.rollback()
            logger.error(f"Error saving OHLCV: {e}")
        finally:
            session.close()

    def save_index_ohlcv(self, df: pd.DataFrame, source: str = None):
        if df.empty:
            return
        session = get_session()
        try:
            for index_name, group in df.groupby("index_name"):
                dates = group["date"].tolist()
                session.query(IndexOHLCV).filter(
                    IndexOHLCV.index_name == index_name, IndexOHLCV.date.in_(dates)
                ).delete(synchronize_session=False)
                for _, row in group.iterrows():
                    session.add(IndexOHLCV(
                        index_name=row["index_name"], date=row["date"],
                        open=row.get("open"), high=row.get("high"),
                        low=row.get("low"), close=row.get("close"),
                        volume=row.get("volume"), source=source or self.backfill_provider.name,
                    ))
            session.commit()
            logger.info(f"Saved {len(df)} index records ({df['index_name'].nunique()} index(es))")
        except Exception as e:
            session.rollback()
            logger.error(f"Error saving index OHLCV: {e}")
        finally:
            session.close()

    # ---------------------------------------------------------------
    # Deep historical backfill (M1) -- via the backfill provider
    # (Yahoo Finance by default), validated on the way in.
    # ---------------------------------------------------------------
    def backfill_symbol(self, symbol: str, years: int = 10) -> pd.DataFrame:
        end = date.today()
        start = end - timedelta(days=365 * years)
        df = self.backfill_provider.get_stock_ohlcv(symbol, start, end)
        if df.empty:
            logger.warning(f"No backfill data returned for {symbol} from {self.backfill_provider.name}")
            return df
        issues = validate_symbol_ohlcv(df, symbol.replace(".NS", ""), start, end)
        if issues:
            log_issues(issues)
        self.save_ohlcv(df, source=self.backfill_provider.name)
        return df

    def backfill_index(self, index_name: str, years: int = 10) -> pd.DataFrame:
        end = date.today()
        start = end - timedelta(days=365 * years)
        df = self.backfill_provider.get_index_ohlcv(index_name, start, end)
        if df.empty:
            logger.warning(f"No backfill data returned for index {index_name} from {self.backfill_provider.name}")
            return df
        self.save_index_ohlcv(df, source=self.backfill_provider.name)
        return df

    def run_full_backfill(self, years: int = 10):
        logger.info("=" * 60)
        logger.info(f"FULL HISTORICAL BACKFILL ({years} years) via {self.backfill_provider.name}")
        logger.info("=" * 60)
        for i, symbol in enumerate(self.nifty_50_symbols):
            self.backfill_symbol(symbol, years=years)
            if (i + 1) % 10 == 0:
                logger.info(f"Backfill progress: {i+1}/{len(self.nifty_50_symbols)}")
            time.sleep(0.3)
        for index_name in INDEX_NAMES:
            self.backfill_index(index_name, years=years)
        logger.info("BACKFILL COMPLETE")

    # ---------------------------------------------------------------
    # Day-to-day incremental update via the live provider (Angel One).
    # Unchanged method names/signatures from before M1 so main.py and
    # auto_alert.py keep working without modification.
    # ---------------------------------------------------------------
    def fetch_angel_data(self, symbol: str, period: str = "2y") -> pd.DataFrame:
        days = 500 if period == "2y" else 250
        end = date.today()
        start = end - timedelta(days=days)
        return self.live_provider.get_stock_ohlcv(symbol, start, end)

    def update_all_stocks(self) -> int:
        """Returns the count of symbols that actually had a row saved
        this run (i.e. Angel One returned data and at least one candle
        survived validation) -- added so callers (the daily auto-run
        report) can report "symbols updated" without re-deriving it by
        re-querying the database. Purely a return-value addition; the
        fetch/validate/save behavior for each symbol is unchanged."""
        logger.info(f"Updating {len(self.nifty_50_symbols)} stocks via {self.live_provider.name}...")
        updated_count = 0
        for i, symbol in enumerate(self.nifty_50_symbols):
            df = self.fetch_angel_data(symbol)
            if not df.empty:
                # Validate before committing (reuses the same
                # validate_symbol_ohlcv()/log_issues() the backfill path
                # already uses -- backfill_symbol(), above -- previously
                # this live path did not validate at all). Issues are
                # logged to DataQualityIssue regardless of type; rows
                # detect_bad_ohlc() flags as structurally invalid
                # (high<low, non-positive price, negative volume, etc.)
                # are additionally dropped before save_ohlcv() so bad
                # candles cannot enter daily_ohlcv.
                clean_symbol = symbol.replace(".NS", "")
                dates = pd.to_datetime(df["date"])
                issues = validate_symbol_ohlcv(df, clean_symbol, dates.min().date(), dates.max().date())
                if issues:
                    log_issues(issues)
                bad_rows = detect_bad_ohlc(df)
                if not bad_rows.empty:
                    logger.warning(f"Rejecting {len(bad_rows)} invalid candle(s) for {symbol}")
                    df = df.drop(bad_rows.index)
                if not df.empty:
                    self.save_ohlcv(df, source=self.live_provider.name)
                    updated_count += 1
            if (i + 1) % 10 == 0:
                logger.info(f"Progress: {i+1}/{len(self.nifty_50_symbols)}")
            time.sleep(0.3)
        logger.info("Update complete!")
        return updated_count

    def run_full_update(self) -> int:
        logger.info("=" * 60)
        logger.info("FULL DATA UPDATE")
        logger.info("=" * 60)
        updated_count = self.update_all_stocks()
        logger.info("=" * 60)
        logger.info("COMPLETE")
        logger.info("=" * 60)
        return updated_count


def main():
    ingestion = DataIngestion()
    ingestion.run_full_update()

if __name__ == "__main__":
    main()
