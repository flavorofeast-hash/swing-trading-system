content = '''import sys
from pathlib import Path
sys.path.insert(0, str(Path(__file__).parent.parent.parent))
import pandas as pd
import yfinance as yf
from typing import List, Optional
import time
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

    def fetch_yahoo_data(self, symbol: str, period: str = "2y") -> pd.DataFrame:
        try:
            ticker = yf.Ticker(symbol)
            df = ticker.history(period=period, interval="1d")
            if df.empty:
                return pd.DataFrame()
            df = df.reset_index()
            df.columns = [c.lower().replace(" ", "_") for c in df.columns]
            if "date" not in df.columns:
                for col in df.columns:
                    if "date" in col:
                        df = df.rename(columns={col: "date"})
                        break
            df["date"] = pd.to_datetime(df["date"]).dt.tz_localize(None).dt.date
            df = df.drop(columns=["stock_splits", "dividends"], errors="ignore")
            df["symbol"] = symbol.replace(".NS", "")
            logger.info(f"Fetched {len(df)} rows for {symbol}")
            return df
        except Exception as e:
            logger.error(f"Error fetching {symbol}: {e}")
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
            df = self.fetch_yahoo_data(symbol)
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
'''

with open('src/data/data_ingestion.py', 'w') as f:
    f.write(content)

print("File replaced successfully!")