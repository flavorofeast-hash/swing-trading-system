#!/usr/bin/env python3
"""M1 historical backfill entry point.

Run this from the project root (swing_trading_system/) once your
environment has normal outbound internet access:

    python scripts/backfill_history.py --years 10

It pulls daily OHLCV for all 50 current NIFTY 50 constituents plus
NIFTY 50 / BANK NIFTY / INDIA VIX index history via Yahoo Finance
(src/data/providers/yahoo_finance.py), validates every symbol on the
way in (src/data/validation.py), logs any data-quality issues to the
data_quality_issues table, and prints a summary.

This could NOT be run to completion inside the sandboxed environment
this was built in -- outbound network access there is restricted to
an allowlist that excludes Yahoo Finance, NSE, and Angel One (all three
were tested and confirmed blocked; see the M1 completion report). Run
it from your own machine or server instead.
"""
import sys
from pathlib import Path
sys.path.insert(0, str(Path(__file__).parent.parent))

import argparse
from src.data.data_ingestion import DataIngestion
from src.data.providers import YahooFinanceProvider
from src.utils.database_setup import setup_database
from src.utils.logger import get_logger

logger = get_logger("backfill_history")


def main():
    parser = argparse.ArgumentParser(description="Backfill historical OHLCV via Yahoo Finance")
    parser.add_argument("--years", type=int, default=10, help="Years of history to backfill (default 10)")
    parser.add_argument("--symbol", type=str, default=None, help="Backfill a single symbol only (e.g. RELIANCE.NS)")
    args = parser.parse_args()

    setup_database()
    ingestion = DataIngestion(backfill_provider=YahooFinanceProvider())

    if not ingestion.backfill_provider.health_check():
        logger.error(
            "Yahoo Finance is not reachable from this environment. "
            "Check your internet connection / proxy settings and retry."
        )
        sys.exit(1)

    if args.symbol:
        df = ingestion.backfill_symbol(args.symbol, years=args.years)
        print(f"{args.symbol}: {len(df)} rows backfilled")
        return

    ingestion.run_full_backfill(years=args.years)
    print("Backfill complete. Check logs/trading_system.log and the "
          "data_quality_issues table for anything flagged.")


if __name__ == "__main__":
    main()
