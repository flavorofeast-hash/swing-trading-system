import sys
from pathlib import Path
sys.path.insert(0, str(Path(__file__).parent.parent.parent))
import pandas as pd
from typing import Dict, List, Optional
from config.settings import SCORING_CONFIG, UNIVERSE_FILTERS, ENTRY_CONFIG
from src.screeners.technical_indicators import TechnicalIndicatorCalculator
from src.utils.logger import get_logger
from src.utils.database_models import get_session, DailyOHLCV

logger = get_logger("master_screener")

class MasterScreener:
    def __init__(self):
        self.config = SCORING_CONFIG
        self.weights = self.config["weights"]
        self.min_score = self.config["min_total_score"]
        self.tech_calc = TechnicalIndicatorCalculator()

    def load_stock_data(self, symbol: str) -> pd.DataFrame:
        session = get_session()
        try:
            records = session.query(DailyOHLCV).filter(DailyOHLCV.symbol == symbol).order_by(DailyOHLCV.date).all()
            if not records:
                return pd.DataFrame()
            data = []
            for r in records:
                data.append({
                    "date": r.date, "open": float(r.open or 0), "high": float(r.high or 0),
                    "low": float(r.low or 0), "close": float(r.close or 0), "volume": int(r.volume or 0)
                })
            return pd.DataFrame(data)
        except Exception as e:
            logger.error(f"Error loading {symbol}: {e}")
            return pd.DataFrame()
        finally:
            session.close()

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

        master_score = trend_score + momentum_score + volume_score + breakout_score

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
            "is_qualified": True, "entry_price": round(entry, 2), "stop_loss": round(stop, 2),
            "target_1": round(targets[0], 2), "target_2": round(targets[1], 2), "target_3": round(targets[2], 2),
            "risk_reward": round(rr, 2), "setup_type": "multi",
        }

    def _score_trend(self, df, latest):
        score = 0
        if latest["ema_50"] > latest["ema_100"] > latest["ema_200"]:
            score += 8
        elif latest["ema_50"] > latest["ema_200"]:
            score += 5
        elif latest["close"] > latest["ema_50"]:
            score += 3
        adx = latest.get("adx_14", 0)
        if adx > 25:
            score += 4
        elif adx > 20:
            score += 2
        if latest["close"] > latest["ema_20"] > latest["ema_50"]:
            score += 3
        elif latest["close"] > latest["ema_20"]:
            score += 1
        return min(20, score)

    def _score_momentum(self, df, latest):
        score = 0
        rsi = latest.get("rsi_14", 50)
        if 50 < rsi < 70:
            score += 5
        if latest.get("macd_histogram", 0) > 0:
            score += 5
        if latest.get("roc_12", 0) > 5:
            score += 3
        if latest.get("volume_ratio", 1) > 1.5:
            score += 2
        return min(15, score)

    def _score_volume(self, df, latest):
        score = 0
        vr = latest.get("volume_ratio", 1)
        if vr > 2:
            score += 8
        elif vr > 1.5:
            score += 6
        elif vr > 1:
            score += 3
        recent_vol = df["volume"].iloc[-5:].mean()
        avg_vol = df["volume"].iloc[-20:].mean()
        if recent_vol < avg_vol * 0.5:
            score += 7
        return min(20, score)

    def _score_breakout(self, df, latest):
        score = 0
        high_52w = df["high"].rolling(252).max().iloc[-1]
        dist = ((high_52w - latest["close"]) / high_52w) * 100
        if dist < 2:
            score += 5
        elif dist < 5:
            score += 4
        elif dist < 10:
            score += 2
        elif dist < 20:
            score += 1
        recent_high = df["high"].iloc[-20:-1].max()
        if latest["close"] > recent_high * 1.01:
            score += 3
        elif latest["close"] > recent_high * 1.005:
            score += 1
        return min(10, score)

    def _calculate_levels(self, df, latest):
        close = latest["close"]
        atr = latest.get("atr_14", close * 0.02)
        stop = df["low"].iloc[-20:].min() - atr
        if stop >= close:
            stop = close - 2 * atr
        risk = close - stop
        return close, stop, [close + 2*risk, close + 3*risk, close + 5*risk]

    def screen_universe(self, symbols: List[str]) -> List[Dict]:
        results = []
        logger.info(f"Screening {len(symbols)} stocks...")
        for symbol in symbols:
            try:
                df = self.load_stock_data(symbol.replace(".NS", ""))
                result = self.screen_stock(symbol, df)
                if result:
                    results.append(result)
                    logger.info(f"QUALIFIED: {symbol} | Score: {result['master_score']} | R:R {result['risk_reward']}")
            except Exception as e:
                logger.error(f"Error screening {symbol}: {e}")
        results.sort(key=lambda x: x["master_score"], reverse=True)
        logger.info(f"Found {len(results)} qualified setups")
        return results

def main():
    from src.data.data_ingestion import DataIngestion
    screener = MasterScreener()
    ingestion = DataIngestion()
    results = screener.screen_universe(ingestion.nifty_50_symbols)
    print("\n" + "="*70)
    print(f"SCREENING RESULTS - {len(results)} setups found")
    print("="*70)
    for r in results[:10]:
        print(f"{r['symbol']:12} | Score: {r['master_score']:3} | Entry: Rs.{r['entry_price']:8.2f} | Stop: Rs.{r['stop_loss']:8.2f} | R:R {r['risk_reward']:.2f} | {r['setup_type']}")
    print("="*70)

if __name__ == "__main__":
    main()
