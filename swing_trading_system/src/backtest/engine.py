import sys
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
