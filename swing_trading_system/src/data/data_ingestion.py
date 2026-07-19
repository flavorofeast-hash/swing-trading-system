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
    def save_ohlcv(self, df: pd.DataFrame, source: str = None) -> bool:
        """Returns True only if the write actually committed, False if
        it was rolled back. Final Acceptance Audit Issue 3: callers
        (update_all_stocks()) previously had no way to distinguish a
        real commit from a swallowed exception -- this return value is
        exactly that signal, so a symbol is never counted as
        successfully updated unless its write genuinely succeeded."""
        if df.empty:
            return True  # nothing to save is a no-op, not a failure
        session = get_session()
        result = False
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
            result = True
        except Exception as e:
            session.rollback()
            logger.error(f"Error saving OHLCV: {e}")
            result = False
        finally:
            # Contract Consistency Audit fix: a session.close() failure
            # here must never override the result computed above (an
            # exception raised inside `finally` previously replaced the
            # pending `return`, so save_ohlcv() could raise instead of
            # returning bool). Cleanup is still attempted and any
            # failure is logged, but it cannot escape or change `result`.
            try:
                session.close()
            except Exception as close_err:
                logger.error(f"Error closing session after save_ohlcv: {close_err}")
        return result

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

    def update_all_stocks(self) -> dict:
        """Returns a per-run summary: {"processed", "succeeded",
        "failed", "skipped", "failed_symbols", "skipped_symbols"}.

        Final Acceptance Audit Issue 2 + Issue 3 fix. Previously this
        loop had two defects, both found by simulating a malformed
        provider response during the audit:

        1. Issue 2 -- an exception raised while fetching or validating
           ANY one symbol (e.g. a partial/malformed API response
           missing expected OHLCV columns) was not caught here at all.
           It propagated out of the whole loop, silently aborting every
           symbol after the failing one for that day -- confirmed via a
           reproduction where a malformed response on symbol 3 of 5
           meant symbols 4 and 5 were never even attempted. Each
           symbol's fetch/validate/save sequence is now wrapped in its
           own try/except: a failure is logged and counted against that
           symbol only, and the loop always continues.

        2. Issue 3 -- a symbol was counted as "updated" whenever the
           provider returned a non-empty dataframe, regardless of
           whether save_ohlcv() actually committed. save_ohlcv() now
           returns True/False (see above), and that return value -- not
           "did the provider respond" -- is what decides success here.

        "skipped" (as opposed to "failed") means the provider returned
        no data, or every candle it returned was structurally invalid
        and got dropped by detect_bad_ohlc() -- both are legitimate
        "nothing to save today" outcomes, not errors.
        """
        processed = 0
        succeeded = 0
        failed = 0
        skipped = 0
        failed_symbols = []
        skipped_symbols = []

        # Contract Consistency Audit fix: everything below (including the
        # setup log line and the len()/enumerate() over nifty_50_symbols)
        # used to sit outside any exception handling. A failure here
        # (e.g. a corrupted symbol list) raised instead of returning the
        # documented summary dict. This outer try/except guarantees a
        # valid dict is always returned; per-symbol handling inside the
        # loop is unchanged.
        try:
            logger.info(f"Updating {len(self.nifty_50_symbols)} stocks via {self.live_provider.name}...")

            for i, symbol in enumerate(self.nifty_50_symbols):
                processed += 1
                try:
                    df = self.fetch_angel_data(symbol)
                    if df.empty:
                        skipped += 1
                        skipped_symbols.append(symbol)
                    else:
                        # Validate before committing (reuses the same
                        # validate_symbol_ohlcv()/log_issues() the backfill
                        # path already uses -- backfill_symbol(), above).
                        # Issues are logged to DataQualityIssue regardless
                        # of type; rows detect_bad_ohlc() flags as
                        # structurally invalid (high<low, non-positive
                        # price, negative volume, etc.) are additionally
                        # dropped before save_ohlcv() so bad candles cannot
                        # enter daily_ohlcv.
                        clean_symbol = symbol.replace(".NS", "")
                        dates = pd.to_datetime(df["date"])
                        issues = validate_symbol_ohlcv(df, clean_symbol, dates.min().date(), dates.max().date())
                        if issues:
                            log_issues(issues)
                        bad_rows = detect_bad_ohlc(df)
                        if not bad_rows.empty:
                            logger.warning(f"Rejecting {len(bad_rows)} invalid candle(s) for {symbol}")
                            df = df.drop(bad_rows.index)
                        if df.empty:
                            # Every candle this symbol returned was
                            # structurally invalid -- nothing left to save.
                            # Not an error: correctly rejected bad data.
                            skipped += 1
                            skipped_symbols.append(symbol)
                        elif self.save_ohlcv(df, source=self.live_provider.name):
                            succeeded += 1
                        else:
                            # save_ohlcv() itself caught and logged the
                            # underlying error already; this is just the
                            # per-symbol accounting for it.
                            failed += 1
                            failed_symbols.append(symbol)
                except Exception as e:
                    # Isolates this ONE symbol's fetch/validation failure
                    # (e.g. a malformed response missing expected columns)
                    # so it cannot abort the remaining symbols in the loop.
                    failed += 1
                    failed_symbols.append(symbol)
                    logger.error(f"Error updating {symbol}: {e}")

                if (i + 1) % 10 == 0:
                    logger.info(f"Progress: {i+1}/{len(self.nifty_50_symbols)}")
                time.sleep(0.3)

            logger.info(
                f"Update complete! processed={processed} succeeded={succeeded} "
                f"failed={failed} skipped={skipped}"
            )
            if failed_symbols:
                logger.warning(f"Failed symbols: {failed_symbols}")
        except Exception as e:
            # Outer-scaffolding failure -- not a per-symbol failure, but
            # the documented -> dict contract still requires a valid
            # summary to be returned rather than an exception. Whatever
            # processed/succeeded/failed/skipped counts were accumulated
            # before the failure are preserved and returned as-is.
            logger.error(f"update_all_stocks() failed outside per-symbol processing: {e}")

        return {
            "processed": processed,
            "succeeded": succeeded,
            "failed": failed,
            "skipped": skipped,
            "failed_symbols": failed_symbols,
            "skipped_symbols": skipped_symbols,
        }

    def run_full_update(self) -> dict:
        # Contract Consistency Audit fix: update_all_stocks() itself now
        # always returns a valid dict (see above), but this wrapper's own
        # logging calls were still unprotected -- a failure there raised
        # instead of returning the documented summary dict. This
        # try/except guarantees the same schema is always returned.
        try:
            logger.info("=" * 60)
            logger.info("FULL DATA UPDATE")
            logger.info("=" * 60)
            summary = self.update_all_stocks()
            logger.info("=" * 60)
            logger.info("COMPLETE")
            logger.info("=" * 60)
            return summary
        except Exception as e:
            logger.error(f"run_full_update() failed outside update_all_stocks(): {e}")
            return {
                "processed": 0,
                "succeeded": 0,
                "failed": 0,
                "skipped": 0,
                "failed_symbols": [],
                "skipped_symbols": [],
            }


def main():
    ingestion = DataIngestion()
    ingestion.run_full_update()

if __name__ == "__main__":
    main()
