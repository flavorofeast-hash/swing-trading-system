import sys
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
