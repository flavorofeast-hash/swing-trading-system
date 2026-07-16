#!/usr/bin/env python3
"""
Swing Trading System - Auto Setup Script
==========================================
Run: python setup_trading_system.py
"""

import os
from pathlib import Path

BASE_DIR = Path("swing_trading_system")

def create_file(path, content):
    full_path = BASE_DIR / path
    full_path.parent.mkdir(parents=True, exist_ok=True)
    with open(full_path, 'w', encoding='utf-8') as f:
        f.write(content)
    print(f"  Created: {path}")

def setup():
    print("=" * 60)
    print("SWING TRADING SYSTEM - AUTO SETUP")
    print("=" * 60)
    print(f"\nCreating project in: {BASE_DIR.absolute()}\n")

    # File 1: requirements.txt
    create_file("requirements.txt", """pandas>=2.0.0
numpy>=1.24.0
scipy>=1.10.0
yfinance>=0.2.18
SQLAlchemy>=2.0.0
streamlit>=1.25.0
plotly>=5.15.0
requests>=2.31.0
python-dotenv>=1.0.0
apscheduler>=3.10.0
""")

    # File 2: .env.example
    create_file(".env.example", """# Swing Trading System - Environment Variables
ANGEL_ONE_API_KEY=your_angel_one_api_key_here
ANGEL_ONE_CLIENT_ID=your_client_id_here
ANGEL_ONE_PASSWORD=your_password_here
ANGEL_ONE_TOTP=your_totp_secret_here
TELEGRAM_BOT_TOKEN=your_telegram_bot_token
TELEGRAM_CHAT_ID=your_chat_id
PAPER_TRADING=True
INITIAL_CAPITAL=500000
""")

    # File 3: main.py
    create_file("main.py", r"""#!/usr/bin/env python3
import sys
from pathlib import Path
sys.path.insert(0, str(Path(__file__).parent))

import argparse
from datetime import datetime

from config.settings import BASE_DIR
from src.utils.database_setup import setup_database
from src.data.data_ingestion import DataIngestion
from src.screeners.master_screener import MasterScreener
from src.backtest.engine import BacktestEngine
from src.utils.logger import get_logger

logger = get_logger("main")

def print_banner():
    print("\n" + "="*60)
    print("       PROFESSIONAL SWING TRADING SYSTEM")
    print("       Institutional-Grade Framework")
    print("="*60 + "\n")

def init_system():
    print("Initializing system...")
    setup_database()
    print("System initialized!")

def update_data():
    print("Updating market data...")
    ingestion = DataIngestion()
    ingestion.run_full_update()

def run_screening():
    print("Running screening engine...")
    screener = MasterScreener()
    print("Use: python main.py --update-data first")

def run_backtest():
    print("Running backtest...")
    engine = BacktestEngine(strategy=None, initial_capital=500000)
    print("Requires historical data")

def launch_dashboard():
    print("Launch dashboard: streamlit run src/dashboard/app.py")

def show_menu():
    print_banner()
    while True:
        print("\nMAIN MENU")
        print("-"*40)
        print("1. Initialize System")
        print("2. Update Market Data")
        print("3. Run Screening Engine")
        print("4. Run Backtest")
        print("5. Launch Dashboard")
        print("0. Exit")
        print("-"*40)
        choice = input("Select option: ").strip()
        if choice == "1": init_system()
        elif choice == "2": update_data()
        elif choice == "3": run_screening()
        elif choice == "4": run_backtest()
        elif choice == "5": launch_dashboard()
        elif choice == "0": print("Goodbye!"); break
        else: print("Invalid option")

def main():
    parser = argparse.ArgumentParser()
    parser.add_argument("--init", action="store_true")
    parser.add_argument("--update-data", action="store_true")
    parser.add_argument("--screen", action="store_true")
    parser.add_argument("--backtest", action="store_true")
    parser.add_argument("--dashboard", action="store_true")
    parser.add_argument("--menu", action="store_true")
    args = parser.parse_args()

    if not any(vars(args).values()): args.menu = True
    if args.init: init_system()
    if args.update_data: update_data()
    if args.screen: run_screening()
    if args.backtest: run_backtest()
    if args.dashboard: launch_dashboard()
    if args.menu: show_menu()

if __name__ == "__main__":
    main()
""")

    # File 4: config/__init__.py
    create_file("config/__init__.py", '"""Configuration package."""\nfrom .settings import *\n')

    # File 5: config/settings.py
    create_file("config/settings.py", r"""import os
from pathlib import Path

BASE_DIR = Path(__file__).parent.parent
DATA_DIR = BASE_DIR / "data"
RAW_DATA_DIR = DATA_DIR / "raw"
PROCESSED_DATA_DIR = DATA_DIR / "processed"
LOGS_DIR = BASE_DIR / "logs"
REPORTS_DIR = BASE_DIR / "reports"
DB_DIR = BASE_DIR / "database"

for d in [DATA_DIR, RAW_DATA_DIR, PROCESSED_DATA_DIR, LOGS_DIR, REPORTS_DIR, DB_DIR]:
    d.mkdir(parents=True, exist_ok=True)

MARKET_CONFIG = {
    "exchange": "NSE", "country": "India", "currency": "INR",
    "market_open": "09:15", "market_close": "15:30",
    "timezone": "Asia/Kolkata",
    "benchmark_index": "^NSEI",
    "vix_symbol": "^INDIAVIX",
}

UNIVERSE_FILTERS = {
    "min_market_cap_cr": 1000, "min_avg_daily_volume": 200000,
    "min_delivery_percent": 50, "min_price": 50,
    "min_free_float_percent": 25, "max_price": 50000,
    "prefer_fno": True, "lookback_days_for_volume": 20,
}

INDICATOR_CONFIG = {
    "ema_periods": [20, 50, 100, 200], "sma_periods": [20, 50, 200],
    "rsi_period": 14, "rsi_overbought": 80, "rsi_oversold": 40,
    "macd_fast": 12, "macd_slow": 26, "macd_signal": 9,
    "adx_period": 14, "adx_strong_trend": 25,
    "atr_period": 14, "atr_long_period": 50, "roc_period": 12,
    "volume_sma_period": 20, "volume_breakout_multiplier": 1.5,
    "volume_dryup_multiplier": 0.5,
}

RS_CONFIG = {
    "lookback_days": 252, "min_rs_rating": 70,
    "preferred_rs_rating": 80, "sector_rs_lookback": 63,
    "strong_sector_threshold": 1.05, "weak_sector_threshold": 0.95,
}

VCP_CONFIG = {
    "min_price_above_ema50": True, "min_price_above_ema100": True,
    "min_price_above_ema200": True, "require_ema_alignment": True,
    "min_1year_return_percent": 20, "max_distance_from_52w_high_percent": 15,
    "max_atr14_to_close_percent": 5, "require_atr14_lt_atr50": True,
    "max_1month_range_percent": 10, "volume_dryup_threshold": 0.5,
    "breakout_volume_multiplier": 1.5, "breakout_above_ema20": True,
    "max_contractions": 5, "min_contractions": 2,
}

SCORING_CONFIG = {
    "weights": {
        "market_trend": 10, "sector_strength": 10, "relative_strength": 15,
        "trend_quality": 20, "momentum": 15, "volume": 20, "breakout": 10,
    },
    "min_total_score": 80, "high_conviction_threshold": 85,
    "multi_strategy_bonus": 5,
    "strategy_weights": {
        "momentum_breakout": 0.20, "pullback_to_trend": 0.15,
        "vcp": 0.20, "52week_high": 0.15, "relative_strength": 0.10,
        "sector_rotation": 0.10, "earnings_momentum": 0.10,
    },
}

ENTRY_CONFIG = {
    "max_gap_at_open_percent": 3, "pullback_to_ema": 20,
    "multi_timeframe_required": True, "candlestick_confirmation": True,
    "no_new_entries_after": "14:30", "min_risk_reward": 2.0,
    "preferred_risk_reward": 3.0,
}

EXIT_CONFIG = {
    "initial_stop_atr_multiplier": 2.0, "vcp_stop_at_buffer_atr": 1.0,
    "pullback_stop_at_buffer_atr": 1.0, "breakeven_at_r": 1.0,
    "trail_20ema_at_r": 2.0, "trail_10ema_at_r": 3.0,
    "time_stop_days": 10, "rsi_momentum_exit_below": 40,
    "partial_profit_1_at_r": 2.0, "partial_profit_2_at_r": 3.0,
    "trail_remaining_at_r": 5.0, "earnings_reduce_days_before": 5,
    "earnings_reduce_percent": 50,
}

POSITION_SIZING = {
    "base_risk_percent": 1.0, "high_volatility_risk_percent": 0.5,
    "low_volatility_risk_percent": 1.5, "a_plus_setup_risk_percent": 1.5,
    "max_position_size_percent": 15, "min_position_size_shares": 1,
}

VIX_REGIMES = {
    "calm": {"max_vix": 15, "risk_percent": 1.5, "max_positions": 10, "max_deployment": 0.85},
    "normal": {"max_vix": 20, "risk_percent": 1.0, "max_positions": 10, "max_deployment": 0.75},
    "elevated": {"max_vix": 25, "risk_percent": 0.75, "max_positions": 8, "max_deployment": 0.60},
    "high": {"max_vix": 30, "risk_percent": 0.5, "max_positions": 5, "max_deployment": 0.40},
    "crisis": {"max_vix": 999, "risk_percent": 0.25, "max_positions": 3, "max_deployment": 0.25},
}

DRAWDOWN_CONFIG = {
    "warning_threshold": 0.05, "alert_threshold": 0.10,
    "halt_threshold": 0.15, "audit_threshold": 0.20,
}

PORTFOLIO_LIMITS = {
    "max_open_positions": 10, "max_portfolio_heat_percent": 6.0,
    "max_sector_exposure_percent": 30.0, "max_correlated_exposure_percent": 3.0,
    "max_sector_positions": 3, "max_correlation": 0.70,
    "min_cash_reserve_percent": 30.0, "max_deployment_percent": 70.0,
}

LOSS_LIMITS = {
    "max_daily_loss_percent": 3.0, "max_weekly_loss_percent": 5.0,
    "max_monthly_loss_percent": 10.0, "max_consecutive_losses": 3,
    "consecutive_loss_penalty": 0.5,
}

BACKTEST_CONFIG = {
    "min_data_years": 5, "slippage_percent": 0.1,
    "brokerage_percent": 0.05, "stt_percent": 0.1,
    "exchange_charges_percent": 0.003, "gst_percent": 18.0,
    "stamp_duty_percent": 0.015,
}

DB_CONFIG = {
    "connection_string": f"sqlite:///{DB_DIR}/trading_system.db",
    "echo": False, "pool_size": 10, "max_overflow": 20,
}

LOGGING_CONFIG = {
    "level": "INFO",
    "format": "%(asctime)s | %(levelname)-8s | %(name)s | %(message)s",
    "file": LOGS_DIR / "trading_system.log",
    "max_bytes": 10_000_000, "backup_count": 5,
}

API_KEYS = {
    "angel_one_api_key": os.getenv("ANGEL_ONE_API_KEY", ""),
    "angel_one_client_id": os.getenv("ANGEL_ONE_CLIENT_ID", ""),
    "angel_one_password": os.getenv("ANGEL_ONE_PASSWORD", ""),
    "angel_one_totp": os.getenv("ANGEL_ONE_TOTP", ""),
}

WATCHLIST_CATEGORIES = [
    "fresh_breakouts", "near_breakouts", "pullbacks",
    "momentum_leaders", "high_relative_strength",
    "earnings_candidates", "vcp_ready",
]
""")

    # File 6-15: __init__.py files
    inits = [
        "src/__init__.py",
        "src/ai/__init__.py",
        "src/backtest/__init__.py",
        "src/dashboard/__init__.py",
        "src/data/__init__.py",
        "src/execution/__init__.py",
        "src/risk/__init__.py",
        "src/screeners/__init__.py",
        "src/strategies/__init__.py",
        "src/utils/__init__.py",
    ]
    for init in inits:
        create_file(init, '"""Package init."""\n')

    # File 16: src/utils/database_models.py
    create_file("src/utils/database_models.py", r"""from sqlalchemy import create_engine, Column, Integer, String, Float, Date, DateTime, Boolean, Text, ForeignKey, DECIMAL, BigInteger, Index, UniqueConstraint
from sqlalchemy.ext.declarative import declarative_base
from sqlalchemy.orm import relationship, sessionmaker
from datetime import datetime
from config.settings import DB_CONFIG

Base = declarative_base()

class DailyOHLCV(Base):
    __tablename__ = 'daily_ohlcv'
    id = Column(Integer, primary_key=True)
    symbol = Column(String(20), nullable=False, index=True)
    date = Column(Date, nullable=False, index=True)
    open = Column(DECIMAL(12, 2))
    high = Column(DECIMAL(12, 2))
    low = Column(DECIMAL(12, 2))
    close = Column(DECIMAL(12, 2))
    volume = Column(BigInteger)
    delivery_volume = Column(BigInteger)
    delivery_percent = Column(DECIMAL(5, 2))

class TechnicalIndicators(Base):
    __tablename__ = 'technical_indicators'
    id = Column(Integer, primary_key=True)
    symbol = Column(String(20), nullable=False, index=True)
    date = Column(Date, nullable=False, index=True)
    ema_20 = Column(DECIMAL(12, 2))
    ema_50 = Column(DECIMAL(12, 2))
    ema_100 = Column(DECIMAL(12, 2))
    ema_200 = Column(DECIMAL(12, 2))
    rsi_14 = Column(DECIMAL(5, 2))
    macd_line = Column(DECIMAL(12, 2))
    macd_signal = Column(DECIMAL(12, 2))
    macd_histogram = Column(DECIMAL(12, 2))
    adx_14 = Column(DECIMAL(5, 2))
    atr_14 = Column(DECIMAL(12, 2))
    atr_50 = Column(DECIMAL(12, 2))
    volume_sma_20 = Column(BigInteger)
    volume_ratio = Column(DECIMAL(5, 2))

class Trade(Base):
    __tablename__ = 'trades'
    id = Column(Integer, primary_key=True)
    symbol = Column(String(20), nullable=False)
    strategy = Column(String(50))
    entry_date = Column(Date)
    entry_price = Column(DECIMAL(12, 2))
    exit_date = Column(Date)
    exit_price = Column(DECIMAL(12, 2))
    quantity = Column(Integer)
    stop_loss = Column(DECIMAL(12, 2))
    pnl = Column(DECIMAL(15, 2))
    status = Column(String(20), default='OPEN')

class PortfolioSnapshot(Base):
    __tablename__ = 'portfolio_snapshots'
    id = Column(Integer, primary_key=True)
    date = Column(Date)
    total_capital = Column(DECIMAL(15, 2))
    deployed_capital = Column(DECIMAL(15, 2))
    open_positions = Column(Integer)
    portfolio_heat = Column(DECIMAL(5, 2))
    daily_pnl = Column(DECIMAL(15, 2))

class Watchlist(Base):
    __tablename__ = 'watchlists'
    id = Column(Integer, primary_key=True)
    category = Column(String(50))
    symbol = Column(String(20))
    date_added = Column(Date)
    master_score = Column(Integer)
    is_active = Column(Boolean, default=True)

def init_database():
    engine = create_engine(DB_CONFIG["connection_string"])
    Base.metadata.create_all(engine)
    return engine

def get_session():
    engine = create_engine(DB_CONFIG["connection_string"])
    Session = sessionmaker(bind=engine)
    return Session()
""")

    # File 17: src/utils/database_setup.py
    create_file("src/utils/database_setup.py", r"""import sys
from pathlib import Path
sys.path.insert(0, str(Path(__file__).parent.parent.parent))
from src.utils.database_models import init_database
from config.settings import DB_DIR

def setup_database():
    print("Setting up database...")
    print(f"Directory: {DB_DIR}")
    engine = init_database()
    print("Database initialized!")
    print("Tables created successfully.")

if __name__ == "__main__":
    setup_database()
""")

    # File 18: src/utils/logger.py
    create_file("src/utils/logger.py", r"""import logging
import logging.handlers
from pathlib import Path
from config.settings import LOGGING_CONFIG, LOGS_DIR

def get_logger(name: str) -> logging.Logger:
    logger = logging.getLogger(name)
    if logger.handlers:
        return logger
    logger.setLevel(getattr(logging, LOGGING_CONFIG["level"]))
    formatter = logging.Formatter(LOGGING_CONFIG["format"])
    log_file = LOGS_DIR / LOGGING_CONFIG["file"].name
    file_handler = logging.handlers.RotatingFileHandler(log_file, maxBytes=LOGGING_CONFIG["max_bytes"], backupCount=LOGGING_CONFIG["backup_count"])
    file_handler.setFormatter(formatter)
    console_handler = logging.StreamHandler()
    console_handler.setFormatter(formatter)
    logger.addHandler(file_handler)
    logger.addHandler(console_handler)
    return logger

class TradeLogger:
    def __init__(self):
        self.logger = get_logger("trading")
    def log_trade_entry(self, symbol, strategy, entry_price, stop_loss, risk, score):
        self.logger.info(f"ENTRY | {symbol} | {strategy} | Entry: Rs.{entry_price:.2f} | Stop: Rs.{stop_loss:.2f} | Risk: Rs.{risk:.2f} | Score: {score}")
    def log_trade_exit(self, symbol, exit_price, pnl, r_multiple, reason):
        self.logger.info(f"EXIT | {symbol} | Exit: Rs.{exit_price:.2f} | P&L: Rs.{pnl:.2f} | R: {r_multiple:.2f} | Reason: {reason}")
""")

    # File 19: src/data/data_ingestion.py
    create_file("src/data/data_ingestion.py", r"""import sys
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
            df.columns = [c.lower().replace(" ", "_") for c in df.columns]
            df = df.drop(columns=["stock_splits", "dividends"], errors="ignore")
            df = df.reset_index()
            df["date"] = pd.to_datetime(df["date"]).dt.date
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
""")

    # File 20: src/screeners/technical_indicators.py
    create_file("src/screeners/technical_indicators.py", r"""import sys
from pathlib import Path
sys.path.insert(0, str(Path(__file__).parent.parent.parent))
import pandas as pd
import numpy as np
from config.settings import INDICATOR_CONFIG
from src.utils.logger import get_logger

logger = get_logger("technical_indicators")

class TechnicalIndicatorCalculator:
    def __init__(self, config=None):
        self.config = config or INDICATOR_CONFIG

    def calculate_all(self, df: pd.DataFrame) -> pd.DataFrame:
        if df.empty or len(df) < 200:
            logger.warning("Insufficient data")
            return df
        df = df.copy().sort_values("date").reset_index(drop=True)
        df = self._moving_averages(df)
        df = self._momentum(df)
        df = self._trend(df)
        df = self._volatility(df)
        df = self._volume(df)
        return df

    def _moving_averages(self, df):
        close = df["close"]
        for p in self.config["ema_periods"]:
            df[f"ema_{p}"] = close.ewm(span=p, adjust=False).mean()
        for p in self.config["sma_periods"]:
            df[f"sma_{p}"] = close.rolling(window=p).mean()
        return df

    def _momentum(self, df):
        close = df["close"]
        delta = close.diff()
        gain = delta.where(delta > 0, 0).rolling(14).mean()
        loss = (-delta.where(delta < 0, 0)).rolling(14).mean()
        df["rsi_14"] = 100 - (100 / (1 + gain / loss))
        ema_fast = close.ewm(span=12, adjust=False).mean()
        ema_slow = close.ewm(span=26, adjust=False).mean()
        df["macd_line"] = ema_fast - ema_slow
        df["macd_signal"] = df["macd_line"].ewm(span=9, adjust=False).mean()
        df["macd_histogram"] = df["macd_line"] - df["macd_signal"]
        df["roc_12"] = ((close - close.shift(12)) / close.shift(12)) * 100
        return df

    def _trend(self, df):
        high, low, close = df["high"], df["low"], df["close"]
        tr1 = high - low
        tr2 = abs(high - close.shift(1))
        tr3 = abs(low - close.shift(1))
        tr = pd.concat([tr1, tr2, tr3], axis=1).max(axis=1)
        plus_dm = high.diff().where(high.diff() > -low.diff(), 0).where(high.diff() > 0, 0)
        minus_dm = -low.diff().where(-low.diff() > high.diff(), 0).where(-low.diff() > 0, 0)
        atr = tr.ewm(alpha=1/14, adjust=False).mean()
        plus_di = 100 * (plus_dm.ewm(alpha=1/14, adjust=False).mean() / atr)
        minus_di = 100 * (minus_dm.ewm(alpha=1/14, adjust=False).mean() / atr)
        dx = 100 * abs(plus_di - minus_di) / (plus_di + minus_di)
        df["adx_14"] = dx.replace([np.inf, -np.inf], 0).fillna(0).ewm(alpha=1/14, adjust=False).mean()
        df["plus_di"] = plus_di
        df["minus_di"] = minus_di
        return df

    def _volatility(self, df):
        high, low, close = df["high"], df["low"], df["close"]
        tr = pd.concat([high - low, abs(high - close.shift(1)), abs(low - close.shift(1))], axis=1).max(axis=1)
        df["atr_14"] = tr.ewm(alpha=1/14, adjust=False).mean()
        df["atr_50"] = tr.ewm(alpha=1/50, adjust=False).mean()
        return df

    def _volume(self, df):
        df["volume_sma_20"] = df["volume"].rolling(20).mean()
        df["volume_ratio"] = df["volume"] / df["volume_sma_20"]
        return df

def calculate_indicators_for_symbol(df: pd.DataFrame) -> pd.DataFrame:
    return TechnicalIndicatorCalculator().calculate_all(df)
""")

    # File 21: src/screeners/vcp_screener.py
    create_file("src/screeners/vcp_screener.py", r"""import sys
from pathlib import Path
sys.path.insert(0, str(Path(__file__).parent.parent.parent))
import pandas as pd
import numpy as np
from typing import Dict, Optional
from config.settings import VCP_CONFIG
from src.screeners.technical_indicators import TechnicalIndicatorCalculator
from src.utils.logger import get_logger

logger = get_logger("vcp_screener")

class VCPScreener:
    def __init__(self, config=None):
        self.config = config or VCP_CONFIG
        self.calc = TechnicalIndicatorCalculator()

    def screen(self, df: pd.DataFrame, symbol: str) -> Optional[Dict]:
        if df.empty or len(df) < 252:
            return None
        df = self.calc.calculate_all(df)
        latest = df.iloc[-1]

        above_ema50 = latest["close"] > latest["ema_50"] if self.config["min_price_above_ema50"] else True
        above_ema100 = latest["close"] > latest["ema_100"] if self.config["min_price_above_ema100"] else True
        above_ema200 = latest["close"] > latest["ema_200"] if self.config["min_price_above_ema200"] else True
        ema_aligned = latest["ema_50"] > latest["ema_100"] > latest["ema_200"] if self.config["require_ema_alignment"] else True

        price_1y = df["close"].iloc[-252] if len(df) >= 252 else df["close"].iloc[0]
        return_1y = ((latest["close"] - price_1y) / price_1y) * 100

        high_52w = df["high"].rolling(252).max().iloc[-1]
        dist_52w = ((high_52w - latest["close"]) / high_52w) * 100

        atr_ratio = (latest["atr_14"] / latest["close"]) * 100
        atr_contracting = latest["atr_14"] < latest["atr_50"] if self.config["require_atr14_lt_atr50"] else True

        high_1m = df["high"].iloc[-21:].max()
        low_1m = df["low"].iloc[-21:].min()
        range_1m = ((high_1m - low_1m) / latest["close"]) * 100

        vol_avg = df["volume"].iloc[-20:].mean()
        vol_dryup = latest["volume"] < vol_avg * self.config["volume_dryup_threshold"]

        if not all([above_ema50, above_ema100, above_ema200, ema_aligned,
                   return_1y >= self.config["min_1year_return_percent"],
                   dist_52w <= self.config["max_distance_from_52w_high_percent"],
                   atr_ratio <= self.config["max_atr14_to_close_percent"],
                   atr_contracting, range_1m <= self.config["max_1month_range_percent"]]):
            return None

        score = 0
        if ema_aligned: score += 20
        if dist_52w < 5: score += 15
        elif dist_52w < 10: score += 10
        if atr_contracting and atr_ratio < 5: score += 20
        if vol_dryup: score += 15
        score += 15 if return_1y > 20 else 10

        pivot = df["high"].iloc[-20:].max()
        stop = df["low"].iloc[-20:].min() - latest["atr_14"]
        if stop >= latest["close"]:
            stop = latest["close"] - 2 * latest["atr_14"]
        risk = latest["close"] - stop

        return {
            "symbol": symbol, "score": min(score, 100),
            "stage": "breakout_ready" if vol_dryup else "contraction",
            "pivot": pivot, "stop_loss": stop,
            "target_1": latest["close"] + 2*risk,
            "target_2": latest["close"] + 3*risk,
            "target_3": latest["close"] + 5*risk,
            "risk_reward": 2.0 if risk > 0 else 0,
            "atr_14": latest["atr_14"],
            "volume_dryup": vol_dryup, "ema_aligned": ema_aligned,
        }
""")

    # File 22: src/screeners/master_screener.py
    create_file("src/screeners/master_screener.py", r"""import sys
from pathlib import Path
sys.path.insert(0, str(Path(__file__).parent.parent.parent))
import pandas as pd
from typing import Dict, List, Optional
from config.settings import SCORING_CONFIG, UNIVERSE_FILTERS, ENTRY_CONFIG
from src.screeners.technical_indicators import TechnicalIndicatorCalculator
from src.utils.logger import get_logger

logger = get_logger("master_screener")

class MasterScreener:
    def __init__(self):
        self.config = SCORING_CONFIG
        self.weights = self.config["weights"]
        self.min_score = self.config["min_total_score"]
        self.tech_calc = TechnicalIndicatorCalculator()

    def screen_stock(self, symbol: str, df: pd.DataFrame) -> Optional[Dict]:
        if df.empty or len(df) < 200:
            return None
        df = self.tech_calc.calculate_all(df)
        latest = df.iloc[-1]

        avg_vol = df["volume"].iloc[-20:].mean()
        if avg_vol < UNIVERSE_FILTERS["min_avg_daily_volume"] or latest["close"] < UNIVERSE_FILTERS["min_price"]:
            return None

        trend_score = self._score_trend(df, latest)
        momentum_score = self._score_momentum(df, latest)
        volume_score = self._score_volume(df, latest)
        breakout_score = self._score_breakout(df, latest)

        master_score = (
            trend_score * self.weights["trend_quality"] // 20 +
            momentum_score * self.weights["momentum"] // 15 +
            volume_score * self.weights["volume"] // 20 +
            breakout_score * self.weights["breakout"] // 10
        )

        if master_score < self.min_score:
            return None

        entry, stop, targets = self._calculate_levels(df, latest)
        risk = entry - stop
        if risk <= 0:
            return None
        rr = (targets[0] - entry) / risk
        if rr < ENTRY_CONFIG["min_risk_reward"]:
            return None

        return {
            "symbol": symbol, "date": latest.get("date"), "master_score": master_score,
            "is_qualified": True, "entry_price": entry, "stop_loss": stop,
            "target_1": targets[0], "target_2": targets[1], "target_3": targets[2],
            "risk_reward": rr, "setup_type": "multi",
        }

    def _score_trend(self, df, latest):
        score = 0
        if latest["ema_50"] > latest["ema_100"] > latest["ema_200"]: score += 8
        elif latest["ema_50"] > latest["ema_200"]: score += 5
        if latest.get("adx_14", 0) > 25: score += 4
        if latest["close"] > latest["ema_20"] > latest["ema_50"]: score += 3
        return min(20, score)

    def _score_momentum(self, df, latest):
        score = 0
        rsi = latest.get("rsi_14", 50)
        if 50 < rsi < 70: score += 5
        if latest.get("macd_histogram", 0) > 0: score += 5
        if latest.get("roc_12", 0) > 5: score += 3
        if latest.get("volume_ratio", 1) > 1.5: score += 2
        return min(15, score)

    def _score_volume(self, df, latest):
        score = 0
        vr = latest.get("volume_ratio", 1)
        if vr > 2: score += 8
        elif vr > 1.5: score += 6
        elif vr > 1: score += 3
        recent_vol = df["volume"].iloc[-5:].mean()
        avg_vol = df["volume"].iloc[-20:].mean()
        if recent_vol < avg_vol * 0.5: score += 7
        return min(20, score)

    def _score_breakout(self, df, latest):
        score = 0
        high_52w = df["high"].rolling(252).max().iloc[-1]
        dist = ((high_52w - latest["close"]) / high_52w) * 100
        if dist < 2: score += 5
        elif dist < 5: score += 4
        recent_high = df["high"].iloc[-20:-1].max()
        if latest["close"] > recent_high * 1.01: score += 3
        return min(10, score)

    def _calculate_levels(self, df, latest):
        close = latest["close"]
        atr = latest.get("atr_14", close * 0.02)
        stop = df["low"].iloc[-20:].min() - atr
        if stop >= close: stop = close - 2 * atr
        risk = close - stop
        return close, stop, [close + 2*risk, close + 3*risk, close + 5*risk]

    def screen_universe(self, stock_data: Dict[str, pd.DataFrame]) -> List[Dict]:
        results = []
        for symbol, df in stock_data.items():
            try:
                result = self.screen_stock(symbol, df)
                if result: results.append(result)
            except Exception as e:
                logger.error(f"Error screening {symbol}: {e}")
        results.sort(key=lambda x: x["master_score"], reverse=True)
        logger.info(f"Found {len(results)} qualified setups")
        return results
""")

    # File 23: src/risk/position_sizing.py
    create_file("src/risk/position_sizing.py", r"""import sys
from pathlib import Path
sys.path.insert(0, str(Path(__file__).parent.parent.parent))
from typing import Dict
from config.settings import POSITION_SIZING, VIX_REGIMES, DRAWDOWN_CONFIG, PORTFOLIO_LIMITS
from src.utils.logger import get_logger

logger = get_logger("position_sizing")

class PositionSizer:
    def __init__(self, total_capital: float = 500000):
        self.total_capital = total_capital
        self.current_capital = total_capital
        self.peak_capital = total_capital
        self.open_positions = []
        self.portfolio_heat = 0.0

    def calculate(self, symbol: str, entry: float, stop: float, vix: float = 20,
                  setup_score: int = 80, drawdown: float = 0) -> Dict:
        risk_pct = self._get_risk_percent(vix, setup_score, drawdown)
        risk_amount = self.current_capital * (risk_pct / 100)
        risk_per_share = abs(entry - stop)
        if risk_per_share <= 0:
            return {"valid": False, "reason": "Invalid stop"}
        shares = int(risk_amount / risk_per_share)
        position_size = shares * entry

        max_pos = self.current_capital * (POSITION_SIZING["max_position_size_percent"] / 100)
        if position_size > max_pos:
            shares = int(max_pos / entry)
            position_size = shares * entry

        projected_heat = self.portfolio_heat + risk_pct
        if projected_heat > PORTFOLIO_LIMITS["max_portfolio_heat_percent"]:
            return {"valid": False, "reason": "Heat limit exceeded"}

        if len(self.open_positions) >= PORTFOLIO_LIMITS["max_open_positions"]:
            return {"valid": False, "reason": "Max positions reached"}

        return {
            "valid": True, "symbol": symbol, "shares": shares,
            "position_size": position_size, "risk_amount": risk_amount,
            "risk_percent": risk_pct, "entry": entry, "stop": stop,
        }

    def _get_risk_percent(self, vix, setup_score, drawdown):
        base = POSITION_SIZING["base_risk_percent"]
        for regime, cfg in VIX_REGIMES.items():
            if vix <= cfg["max_vix"]:
                base = cfg["risk_percent"]
                break
        if setup_score >= 90: base *= 1.5
        elif setup_score >= 85: base *= 1.2
        elif setup_score < 70: base *= 0.8
        if drawdown >= DRAWDOWN_CONFIG["audit_threshold"]: base *= 0.25
        elif drawdown >= DRAWDOWN_CONFIG["halt_threshold"]: base *= 0.5
        elif drawdown >= DRAWDOWN_CONFIG["alert_threshold"]: base *= 0.75
        elif drawdown >= DRAWDOWN_CONFIG["warning_threshold"]: base *= 0.9
        return min(base, POSITION_SIZING["base_risk_percent"] * 1.5)
""")

    # File 24: src/execution/order_manager.py
    create_file("src/execution/order_manager.py", r"""import sys
from pathlib import Path
sys.path.insert(0, str(Path(__file__).parent.parent.parent))
from datetime import datetime
from typing import Dict, List, Optional
from config.settings import API_KEYS
from src.utils.logger import get_logger, TradeLogger

logger = get_logger("order_manager")
trade_logger = TradeLogger()

class OrderManager:
    def __init__(self, paper_trading: bool = True):
        self.paper_trading = paper_trading
        self.positions: Dict[str, Dict] = {}
        self.trade_history: List[Dict] = []
        self.order_counter = 0

    def place_entry(self, symbol: str, quantity: int, entry_price: float,
                    stop_loss: float, targets: List[float]) -> Dict:
        self.order_counter += 1
        order_id = f"PAPER_{self.order_counter}" if self.paper_trading else f"LIVE_{self.order_counter}"
        self.positions[symbol] = {
            "entry_price": entry_price, "quantity": quantity,
            "stop_loss": stop_loss, "targets": targets,
            "status": "OPEN", "entry_time": datetime.now(),
        }
        trade_logger.log_trade_entry(symbol, "Multi-Strategy", entry_price, stop_loss,
            quantity * (entry_price - stop_loss), 0)
        logger.info(f"PAPER ENTRY: {quantity} {symbol} @ Rs.{entry_price:.2f}")
        return {"order_id": order_id, "status": "OPEN"}

    def place_exit(self, symbol: str, quantity: int, exit_price: float, reason: str) -> Optional[Dict]:
        if symbol not in self.positions:
            return None
        pos = self.positions[symbol]
        pnl = (exit_price - pos["entry_price"]) * quantity
        pos["status"] = "CLOSED"
        pos["exit_price"] = exit_price
        pos["exit_time"] = datetime.now()
        pos["pnl"] = pnl
        pos["exit_reason"] = reason
        self.trade_history.append(pos)
        del self.positions[symbol]
        trade_logger.log_trade_exit(symbol, exit_price, pnl, 0, reason)
        return {"pnl": pnl, "status": "CLOSED"}

    def check_stop(self, symbol: str, current_price: float) -> bool:
        if symbol not in self.positions:
            return False
        if current_price <= self.positions[symbol]["stop_loss"]:
            self.place_exit(symbol, self.positions[symbol]["quantity"], current_price, "STOP_LOSS")
            return True
        return False

    def get_open_positions(self) -> Dict:
        return self.positions
""")

    # File 25: src/backtest/engine.py
    create_file("src/backtest/engine.py", r"""import sys
from pathlib import Path
sys.path.insert(0, str(Path(__file__).parent.parent.parent))
import pandas as pd
import numpy as np
from datetime import datetime
from typing import Dict, List
from config.settings import BACKTEST_CONFIG
from src.utils.logger import get_logger

logger = get_logger("backtest")

class BacktestEngine:
    def __init__(self, strategy, initial_capital: float = 500000,
                 start_date: str = "2020-01-01", end_date: str = "2024-12-31"):
        self.strategy = strategy
        self.initial_capital = initial_capital
        self.capital = initial_capital
        self.start_date = pd.to_datetime(start_date)
        self.end_date = pd.to_datetime(end_date)
        self.trades: List[Dict] = []
        self.equity_curve: List[Dict] = []
        self.open_positions: List[Dict] = []

    def run(self, stock_data: Dict[str, pd.DataFrame]) -> Dict:
        logger.info(f"Backtest: {self.start_date.date()} to {self.end_date.date()}")
        dates = pd.date_range(self.start_date, self.end_date, freq="B")
        for date in dates:
            self.equity_curve.append({"date": date, "capital": self.capital})
            self._manage_positions(date, stock_data)
            if len(self.open_positions) < 10:
                self._find_setups(date, stock_data)
        self._close_all(stock_data)
        return self._metrics()

    def _manage_positions(self, date, stock_data):
        for pos in self.open_positions[:]:
            sym = pos["symbol"]
            if sym not in stock_data: continue
            df = stock_data[sym]
            day = df[df["date"] == date.date()]
            if day.empty: continue
            price = day["close"].iloc[0]
            if price <= pos["stop_loss"]:
                self._close(pos, price, date, "STOP_LOSS")
            elif price >= pos["targets"][0]:
                self._close(pos, price, date, "TARGET")

    def _find_setups(self, date, stock_data):
        for sym, df in stock_data.items():
            if len(self.open_positions) >= 10: break
            mask = df["date"] <= date.date()
            if mask.sum() < 200: continue
            latest = df[mask].iloc[-1]
            if latest["close"] > latest.get("ema_50", 0) and latest.get("volume_ratio", 1) > 1.2:
                self._enter(sym, latest, date)

    def _enter(self, sym, latest, date):
        entry = latest["close"]
        atr = latest.get("atr_14", entry * 0.02)
        stop = entry - 2 * atr
        risk = entry - stop
        if risk <= 0: return
        shares = int(self.capital * 0.01 / risk)
        if shares <= 0: return
        self.capital -= shares * entry
        self.open_positions.append({
            "symbol": sym, "entry_date": date, "entry_price": entry,
            "shares": shares, "stop_loss": stop,
            "targets": [entry + 2*risk, entry + 3*risk, entry + 5*risk],
        })

    def _close(self, pos, price, date, reason):
        pnl = (price - pos["entry_price"]) * pos["shares"]
        self.capital += pos["shares"] * price
        self.trades.append({
            "symbol": pos["symbol"], "entry_date": pos["entry_date"],
            "exit_date": date, "entry_price": pos["entry_price"],
            "exit_price": price, "pnl": pnl, "exit_reason": reason,
        })
        if pos in self.open_positions:
            self.open_positions.remove(pos)

    def _close_all(self, stock_data):
        for pos in self.open_positions[:]:
            sym = pos["symbol"]
            if sym in stock_data:
                self._close(pos, stock_data[sym]["close"].iloc[-1], self.end_date, "END")

    def _metrics(self) -> Dict:
        if not self.trades:
            return {"total_return": 0, "win_rate": 0, "trades": 0}
        df = pd.DataFrame(self.trades)
        wins = len(df[df["pnl"] > 0])
        total = len(df)
        return {
            "total_return": ((self.capital - self.initial_capital) / self.initial_capital) * 100,
            "win_rate": (wins / total) * 100 if total > 0 else 0,
            "trades": total, "winning_trades": wins,
            "profit_factor": abs(df[df["pnl"] > 0]["pnl"].sum() / df[df["pnl"] <= 0]["pnl"].sum()) if len(df[df["pnl"] <= 0]) > 0 else float('inf'),
        }
""")

    # File 26: src/dashboard/app.py
    create_file("src/dashboard/app.py", r"""import sys
from pathlib import Path
sys.path.insert(0, str(Path(__file__).parent.parent.parent))
import streamlit as st
import pandas as pd
import numpy as np
import plotly.graph_objects as go
from datetime import datetime

st.set_page_config(page_title="Swing Trading System", page_icon="📈", layout="wide")

def render_header():
    st.title("🏛️ Swing Trading System")
    st.caption(f"{datetime.now().strftime('%A, %d %B %Y | %H:%M')}")

def render_market_health():
    st.subheader("🌍 Market Health")
    c1, c2, c3, c4, c5 = st.columns(5)
    c1.metric("Nifty 50", "24,500", "+0.8%")
    c2.metric("Bank Nifty", "52,100", "+1.2%")
    c3.metric("India VIX", "16.5", "-2.3%", delta_color="inverse")
    c4.metric("Breadth", "62%", "+5%")
    c5.metric("Regime", "BULLISH")

def render_portfolio():
    st.subheader("💼 Portfolio")
    c1, c2, c3, c4 = st.columns(4)
    c1.metric("Capital", "Rs.500,000")
    c2.metric("Deployed", "Rs.320,000", "64%")
    c3.metric("P&L", "Rs.45,000", "+9%")
    c4.metric("Positions", "5/10")

def render_watchlists():
    st.subheader("🔍 Watchlists")
    tabs = st.tabs(["Fresh Breakouts", "Near Breakouts", "VCP Ready", "Pullbacks"])
    for tab in tabs:
        with tab:
            df = pd.DataFrame({
                "Symbol": ["RELIANCE", "TCS", "INFY"],
                "Score": [92, 88, 85],
                "Setup": ["VCP", "Pullback", "Momentum"],
                "Entry": ["Rs.2,550", "Rs.4,200", "Rs.1,850"],
            })
            st.dataframe(df, use_container_width=True)

def render_charts():
    st.subheader("📈 Performance")
    c1, c2 = st.columns(2)
    with c1:
        dates = pd.date_range("2024-01-01", periods=180, freq="D")
        equity = 500000 * (1 + np.cumsum(np.random.randn(180) * 0.002 + 0.001))
        fig = go.Figure(go.Scatter(x=dates, y=equity, mode='lines', line=dict(color='#1f77b4')))
        fig.update_layout(title="Equity Curve", height=350)
        st.plotly_chart(fig, use_container_width=True)
    with c2:
        months = ["Jan", "Feb", "Mar", "Apr", "May", "Jun"]
        returns = [4.2, 3.8, 5.1, 2.9, 4.5, 3.2]
        colors = ['#2ecc71' if r > 0 else '#e74c3c' for r in returns]
        fig = go.Figure(go.Bar(x=months, y=returns, marker_color=colors, text=[f"{r}%" for r in returns], textposition='auto'))
        fig.update_layout(title="Monthly Returns", height=350)
        st.plotly_chart(fig, use_container_width=True)

def main():
    render_header()
    render_market_health()
    st.divider()
    render_portfolio()
    st.divider()
    render_watchlists()
    st.divider()
    render_charts()
    st.caption("Swing Trading System v1.0 | Educational purposes only")

if __name__ == "__main__":
    main()
""")

    # File 27: src/ai/trade_review.py
    create_file("src/ai/trade_review.py", r"""from typing import Dict, List

class TradeReviewAI:
    def review(self, trade: Dict, history: List[Dict]) -> Dict:
        mistakes = []
        if trade.get("risk_percent", 0) > 2:
            mistakes.append("Oversized position")
        if trade.get("risk_reward", 2) < 1.5:
            mistakes.append("Poor R:R ratio")
        if trade.get("emotion_score", 5) < 4:
            mistakes.append("Stress trading detected")

        recommendations = []
        for m in mistakes:
            if "Oversized" in m: recommendations.append("Stick to 1% risk rule")
            elif "R:R" in m: recommendations.append("Wait for 2:1 minimum R:R")
            elif "Stress" in m: recommendations.append("Take a break after losses")

        pnl = trade.get("pnl", 0)
        grade = "A" if pnl > 0 and not mistakes else "B" if pnl > 0 else "C"

        return {
            "grade": grade, "mistakes": mistakes,
            "recommendations": recommendations if recommendations else ["Good execution"],
        }
""")

    # Create empty directories
    for folder in ["database", "data/raw", "data/processed", "logs", "reports", "notebooks", "tests"]:
        (BASE_DIR / folder).mkdir(parents=True, exist_ok=True)
        print(f"  Created: {folder}/")

    print("\n" + "=" * 60)
    print("SETUP COMPLETE - 27 files created")
    print("=" * 60)
    print("\nNext steps:")
    print("  1. cd swing_trading_system")
    print("  2. python -m venv venv")
    print("  3. venv\\Scripts\\activate  (Windows)")
    print("     source venv/bin/activate  (Mac/Linux)")
    print("  4. pip install -r requirements.txt")
    print("  5. python src/utils/database_setup.py")
    print("  6. python main.py --menu")
    print("\nDashboard: streamlit run src/dashboard/app.py")

if __name__ == "__main__":
    setup()
