import sys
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
