from sqlalchemy import create_engine, Column, Integer, String, Float, Date, DateTime, Boolean, Text, ForeignKey, DECIMAL, BigInteger, Index, UniqueConstraint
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
