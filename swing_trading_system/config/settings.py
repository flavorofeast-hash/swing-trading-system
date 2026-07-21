import os
from pathlib import Path
from dotenv import load_dotenv

BASE_DIR = Path(__file__).parent.parent

# Load variables from swing_trading_system/.env into the process environment.
# Without this call, python-dotenv being installed does nothing -- os.getenv()
# below would silently read empty strings even with a correctly filled-in .env.
load_dotenv(BASE_DIR / ".env")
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
    "min_total_score": 25, "high_conviction_threshold": 85,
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
    "no_new_entries_after": "14:30", "min_risk_reward": 1.0,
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

TELEGRAM_CONFIG = {
    "bot_token": os.getenv("TELEGRAM_BOT_TOKEN", ""),
    "chat_id": os.getenv("TELEGRAM_CHAT_ID", ""),
}

# Email fallback for the daily auto-run notification layer (Phase 3).
# No values are set in .env today -- absent by default, same as every
# other credential here, and the notification layer is required to
# detect that and skip gracefully rather than treat it as an error.
EMAIL_CONFIG = {
    "smtp_host": os.getenv("SMTP_HOST", ""),
    "smtp_port": os.getenv("SMTP_PORT", "587"),
    "smtp_user": os.getenv("SMTP_USER", ""),
    "smtp_password": os.getenv("SMTP_PASSWORD", ""),
    "from_addr": os.getenv("EMAIL_FROM", ""),
    "to_addr": os.getenv("EMAIL_TO", ""),
}

_PLACEHOLDER_VALUES = {
    "", "your_angel_one_api_key_here", "your_client_id_here",
    "your_password_here", "your_totp_secret_here",
    "your_telegram_bot_token", "your_chat_id",
}


def validate_credentials(require: list = None) -> list:
    """Return a list of human-readable problems with configured credentials.

    An empty list means every checked credential is present and does not
    match one of the placeholder values shipped in .env.example. Callers
    (main.py, auto_alert.py) should refuse to run live actions -- broker
    login, Telegram sends -- when this returns anything.
    """
    # Core fields, checked by default (unchanged from before Phase 3) --
    # callers gating a broker login or a Telegram send on "no problems"
    # must not start failing just because email is unconfigured, since
    # email is an optional fallback channel, not a requirement.
    fields = {
        "ANGEL_ONE_API_KEY": API_KEYS["angel_one_api_key"],
        "ANGEL_ONE_CLIENT_ID": API_KEYS["angel_one_client_id"],
        "ANGEL_ONE_PASSWORD": API_KEYS["angel_one_password"],
        "ANGEL_ONE_TOTP": API_KEYS["angel_one_totp"],
        "TELEGRAM_BOT_TOKEN": TELEGRAM_CONFIG["bot_token"],
        "TELEGRAM_CHAT_ID": TELEGRAM_CONFIG["chat_id"],
    }
    # Optional fields -- only checked when explicitly asked for via
    # `require=[...]` (the notification layer does this to decide
    # whether EmailNotifier can run), so they never affect the
    # zero-argument "is core trading config OK" check above.
    optional_fields = {
        "SMTP_HOST": EMAIL_CONFIG["smtp_host"],
        "SMTP_USER": EMAIL_CONFIG["smtp_user"],
        "SMTP_PASSWORD": EMAIL_CONFIG["smtp_password"],
        "EMAIL_FROM": EMAIL_CONFIG["from_addr"],
        "EMAIL_TO": EMAIL_CONFIG["to_addr"],
    }
    if require:
        fields = {**fields, **optional_fields}
        fields = {k: v for k, v in fields.items() if k in require}
    return [
        f"{name} is missing or still a placeholder value (check .env)"
        for name, value in fields.items()
        if value in _PLACEHOLDER_VALUES
    ]

# Trade Performance Analytics (evaluates yesterday's MasterScreener
# recommendations against today's actual OHLC). Additive only -- does
# not touch SCORING_CONFIG/ENTRY_CONFIG/EXIT_CONFIG, so the screening
# and position-sizing logic those drive is completely unchanged.
PERFORMANCE_CONFIG = {
    # A recommendation is considered triggered only if the session's
    # high reaches entry_price on the very next trading day covered by
    # this module (single-day look-forward window -- see
    # src/trade_performance.py's module docstring for why this is not
    # a multi-day open-position tracker). If it never reaches
    # entry_price that day, the outcome is NO_TRADE, not a rolling wait.
    "single_day_window": True,
    "history_csv": "performance_history.csv",
}

WATCHLIST_CATEGORIES = [
    "fresh_breakouts", "near_breakouts", "pullbacks",
    "momentum_leaders", "high_relative_strength",
    "earnings_candidates", "vcp_ready",
]
