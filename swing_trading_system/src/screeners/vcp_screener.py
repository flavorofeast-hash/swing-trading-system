import sys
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
