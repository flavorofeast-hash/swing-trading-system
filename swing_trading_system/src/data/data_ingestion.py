import sys
from pathlib import Path
sys.path.insert(0, str(Path(__file__).parent.parent.parent))
import pandas as pd
from typing import List, Optional
import time
from datetime import datetime, timedelta
from config.settings import RAW_DATA_DIR, UNIVERSE_FILTERS
from src.utils.database_models import DailyOHLCV, get_session
from src.utils.logger import get_logger

logger = get_logger("data_ingestion")

class DataIngestion:
    def __init__(self):
        self.nifty_50_symbols = [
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

    def fetch_angel_data(self, symbol: str, period: str = "2y") -> pd.DataFrame:
        from src.data.angel_one_client import AngelOneClient
        from config.angel_one_tokens import NSE_TOKENS

        try:
            token = NSE_TOKENS.get(symbol.replace(".NS", ""))
            if not token:
                logger.error(f"No token found for {symbol}")
                return pd.DataFrame()

            client = AngelOneClient()
            if not client.login():
                logger.error(f"Angel One login failed for {symbol}")
                return pd.DataFrame()

            days = 500 if period == "2y" else 250
            from_date = (datetime.now() - timedelta(days=days)).strftime("%Y-%m-%d %H:%M")
            to_date = datetime.now().strftime("%Y-%m-%d %H:%M")

            df = client.get_historical_data(
                symbol_token=token,
                from_date=from_date,
                to_date=to_date
            )

            if df.empty:
                return pd.DataFrame()

            # Drop existing 'date' column if present (from get_historical_data)
            if 'date' in df.columns:
                df = df.drop(columns=['date'])
            
            # Rename timestamp to date
            df = df.rename(columns={
                'timestamp': 'date'
            })

            # Convert timezone-aware datetime to plain Python date
            df['date'] = pd.to_datetime(df['date']).dt.tz_localize(None).dt.date
            df['symbol'] = symbol.replace(".NS", "")
            logger.info(f"Fetched {len(df)} rows for {symbol} from Angel One")
            return df

        except Exception as e:
            logger.error(f"Error fetching {symbol} from Angel One: {e}")
            return pd.DataFrame()

    def save_ohlcv(self, df: pd.DataFrame):
        if df.empty: return
        session = get_session()
        try:
            for _, row in df.iterrows():
                record = DailyOHLCV(symbol=row["symbol"], date=row["date"],
                    open=row.get("open"), high=row.get("high"),
                    low=row.get("low"), close=row.get("close"), volume=row.get("volume"))
                session.merge(record)
            session.commit()
            logger.info(f"Saved {len(df)} records")
        except Exception as e:
            session.rollback()
            logger.error(f"Error: {e}")
        finally:
            session.close()

    def update_all_stocks(self):
        logger.info(f"Updating {len(self.nifty_50_symbols)} stocks...")
        for i, symbol in enumerate(self.nifty_50_symbols):
            df = self.fetch_angel_data(symbol)
            if not df.empty:
                self.save_ohlcv(df)
            if (i + 1) % 10 == 0:
                logger.info(f"Progress: {i+1}/{len(self.nifty_50_symbols)}")
            time.sleep(0.3)
        logger.info("Update complete!")

    def run_full_update(self):
        logger.info("=" * 60)
        logger.info("FULL DATA UPDATE")
        logger.info("=" * 60)
        self.update_all_stocks()
        logger.info("=" * 60)
        logger.info("COMPLETE")
        logger.info("=" * 60)

def main():
    ingestion = DataIngestion()
    ingestion.run_full_update()

if __name__ == "__main__":
    main()
