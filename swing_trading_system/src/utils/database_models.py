from sqlalchemy import create_engine, Column, Integer, String, Float, Date, DateTime, Boolean, Text, ForeignKey, DECIMAL, BigInteger, Index, UniqueConstraint
from sqlalchemy.ext.declarative import declarative_base
from sqlalchemy.orm import relationship, sessionmaker
from datetime import datetime
import config.settings as _settings_module

Base = declarative_base()

class DailyOHLCV(Base):
    __tablename__ = 'daily_ohlcv'
    __table_args__ = (
        UniqueConstraint('symbol', 'date', name='uq_daily_ohlcv_symbol_date'),
    )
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
    source = Column(String(20), default='angel_one')  # which provider this row came from
    adjusted_for_corp_actions = Column(Boolean, default=False)

class IndexOHLCV(Base):
    """Daily OHLCV for indices: NIFTY 50, BANK NIFTY, India VIX, and
    sector indices. Separate from DailyOHLCV because indices have no
    delivery data, no corporate actions, and are queried differently
    (by index_name, not by a stock universe)."""
    __tablename__ = 'index_ohlcv'
    __table_args__ = (
        UniqueConstraint('index_name', 'date', name='uq_index_ohlcv_name_date'),
    )
    id = Column(Integer, primary_key=True)
    index_name = Column(String(30), nullable=False, index=True)  # NIFTY50, BANKNIFTY, INDIAVIX, NIFTYIT, ...
    date = Column(Date, nullable=False, index=True)
    open = Column(DECIMAL(12, 2))
    high = Column(DECIMAL(12, 2))
    low = Column(DECIMAL(12, 2))
    close = Column(DECIMAL(12, 2))
    volume = Column(BigInteger, nullable=True)
    source = Column(String(20), default='yahoo_finance')

class CorporateAction(Base):
    """Splits, bonuses, and dividends. Used to detect and explain
    overnight price jumps that are not real gaps, and (in a later
    milestone) to adjust historical OHLCV so indicators don't see a
    fake 1-day 50% drop on a 1:1 bonus."""
    __tablename__ = 'corporate_actions'
    __table_args__ = (
        UniqueConstraint('symbol', 'ex_date', 'action_type', name='uq_corp_action'),
    )
    id = Column(Integer, primary_key=True)
    symbol = Column(String(20), nullable=False, index=True)
    ex_date = Column(Date, nullable=False, index=True)
    action_type = Column(String(20))  # SPLIT, BONUS, DIVIDEND
    ratio_from = Column(DECIMAL(10, 4), nullable=True)  # e.g. split 1 -> 5: from=1, to=5
    ratio_to = Column(DECIMAL(10, 4), nullable=True)
    amount = Column(DECIMAL(12, 4), nullable=True)  # dividend amount per share
    applied = Column(Boolean, default=False)

class DeliveryData(Base):
    """NSE delivery % -- a proxy for genuine (non-intraday, non-F&O-hedge)
    investment demand. Sourced separately from OHLCV because NSE bhavcopy
    delivery reports and broker candle APIs are different feeds."""
    __tablename__ = 'delivery_data'
    __table_args__ = (
        UniqueConstraint('symbol', 'date', name='uq_delivery_symbol_date'),
    )
    id = Column(Integer, primary_key=True)
    symbol = Column(String(20), nullable=False, index=True)
    date = Column(Date, nullable=False, index=True)
    traded_qty = Column(BigInteger)
    delivery_qty = Column(BigInteger)
    delivery_percent = Column(DECIMAL(5, 2))
    source = Column(String(20), default='nse_bhavcopy')

class MarketBreadth(Base):
    """Daily advance/decline and % of universe above key moving
    averages -- feeds the Market Regime Engine's breadth overlay
    (Phase 3 design, Section 2.3)."""
    __tablename__ = 'market_breadth'
    id = Column(Integer, primary_key=True)
    date = Column(Date, nullable=False, unique=True, index=True)
    advances = Column(Integer)
    declines = Column(Integer)
    unchanged = Column(Integer)
    advance_decline_ratio = Column(DECIMAL(6, 3))
    pct_above_50dma = Column(DECIMAL(5, 2))
    pct_above_200dma = Column(DECIMAL(5, 2))
    distribution_day = Column(Boolean, default=False)  # index down >0.2% on higher volume than prior session
    source = Column(String(20), default='computed')  # computed from daily_ohlcv, or a vendor feed

class FiiDiiActivity(Base):
    """FII/DII daily net flows, in Rs. crore. Contextual/confirming
    input only per the Phase 3 design -- never a standalone gate."""
    __tablename__ = 'fii_dii_activity'
    id = Column(Integer, primary_key=True)
    date = Column(Date, nullable=False, unique=True, index=True)
    fii_buy_cr = Column(DECIMAL(14, 2))
    fii_sell_cr = Column(DECIMAL(14, 2))
    fii_net_cr = Column(DECIMAL(14, 2))
    dii_buy_cr = Column(DECIMAL(14, 2))
    dii_sell_cr = Column(DECIMAL(14, 2))
    dii_net_cr = Column(DECIMAL(14, 2))
    source = Column(String(30), default='nse_provisional')

class DataQualityIssue(Base):
    """Every problem the validation layer (src/data/validation.py)
    finds gets logged here -- missing candles, duplicates, bad OHLC,
    timezone issues, suspected unadjusted corporate actions, API
    failures -- so data quality has a queryable history instead of
    only living in log files."""
    __tablename__ = 'data_quality_issues'
    id = Column(Integer, primary_key=True)
    table_name = Column(String(50), nullable=False)
    symbol = Column(String(20), nullable=True, index=True)
    date = Column(Date, nullable=True, index=True)
    issue_type = Column(String(50), nullable=False)  # MISSING_CANDLE, DUPLICATE, BAD_OHLC, TIMEZONE, UNADJUSTED_JUMP, API_FAILURE
    detail = Column(Text)
    detected_at = Column(DateTime, default=datetime.utcnow)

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
    # Read config.settings.DB_CONFIG live (via the module object, not a
    # name bound at import time) so this keeps working correctly even if
    # something reloads config.settings during a test session (e.g.
    # tests/test_config.py's importlib.reload(settings) calls, which
    # replace config.settings.DB_CONFIG with a new dict object -- a
    # stale `from config.settings import DB_CONFIG` binding here would
    # silently keep pointing at the old, orphaned dict forever after,
    # so any later monkeypatch.setitem(settings.DB_CONFIG, ...) in a
    # test would have no effect on what this function actually uses).
    engine = create_engine(_settings_module.DB_CONFIG["connection_string"])
    Base.metadata.create_all(engine)
    return engine

def get_session():
    engine = create_engine(_settings_module.DB_CONFIG["connection_string"])
    Session = sessionmaker(bind=engine)
    return Session()
