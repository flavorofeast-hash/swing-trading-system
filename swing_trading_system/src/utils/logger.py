import logging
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
