"""Paper Trading configuration. Additive only -- does not read from or
write to src/selection/config.py or src/entry_v2/config.py, and
introduces no new trading parameter (threshold, weight, or score) of
its own. The only things configured here are operational: starting
virtual capital, where state is persisted, and which two engines run
side by side.
"""
from pathlib import Path

# Each engine gets its own virtual portfolio, same starting capital as
# the M4.7/M4.8 backtest comparison, so results stay directly
# comparable to the existing validation framework (same starting
# conditions, only the entry engine differs -- the whole point of the
# controlled comparison the user asked for in M4.7-M4.9).
PAPER_TRADING_CAPITAL_RS = 1_000_000.0

ENGINES = ("V1", "V2")

# Where persisted portfolio/recommendation state lives. A real
# deployment would point this at a durable path; the default here is
# relative to the project root so `python -m src.paper_trading...`
# works the same way the rest of this project's CLI-style entry
# points already do.
DEFAULT_STATE_DIR = Path("paper_trading_state")

# Recommendations and closed trades are appended to JSONL logs (one
# JSON object per line) rather than rewritten wholesale every day --
# append-only, crash-safe, diff-friendly, and trivially replayable.
RECOMMENDATIONS_LOG_FILENAME = "recommendations_log.jsonl"
TRADES_LOG_FILENAME = "trades_log.jsonl"
PORTFOLIO_STATE_FILENAME = "portfolio_state.json"
PROCESSED_DATES_FILENAME = "processed_dates.json"
