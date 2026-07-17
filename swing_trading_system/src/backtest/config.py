"""Every backtest/validation threshold, cost assumption, and window
size the M4 Research & Validation Framework uses. Same discipline as
src/regime/config.py and src/selection/config.py: no magic numbers
scattered across the engine, cost model, walk-forward harness, Monte
Carlo engine, or sensitivity analyzer -- only here.
"""

# ---------------------------------------------------------------------
# Transaction cost model -- Indian equity DELIVERY trades, sourced from
# Angel One's published 2025 fee schedule (this project's live broker,
# see src/data/providers/angel_one.py) and NSE/SEBI's published
# statutory charges. Every rate below was verified via web search on
# 2026-07-16 against angelone.in/support/charges-and-cashbacks and
# nseindia.com's stamp-duty page -- not carried over from the legacy
# BACKTEST_CONFIG placeholder in config/settings.py, which predated
# Angel One's Nov 2024 brokerage change and omitted DP charges
# entirely. See docs/M4_Research_Validation_Framework_Design.docx,
# Section on Realistic Execution, for citations.
# ---------------------------------------------------------------------
# Brokerage: Rs 20 or 0.1% of order value, whichever is LOWER, floored
# at Rs 5 per executed order (per leg -- i.e. charged on entry and
# again on exit, since each is a separate order).
BROKERAGE_PCT_OF_ORDER = 0.001          # 0.1%
BROKERAGE_FLAT_CAP_RS = 20.0
BROKERAGE_MIN_RS = 5.0

# Securities Transaction Tax: delivery equity is charged on BOTH the
# buy and the sell leg (unlike intraday, which is sell-side only).
STT_PCT_PER_SIDE = 0.001                # 0.1%

# NSE exchange transaction charges, both sides.
EXCHANGE_TXN_CHARGE_PCT_PER_SIDE = 0.0000325   # 0.00325%

# SEBI turnover fee, both sides (Rs 10/crore == 0.0001%).
SEBI_TURNOVER_FEE_PCT_PER_SIDE = 0.000001

# GST applies to (brokerage + exchange transaction charges + SEBI
# turnover fee) only -- never to STT or stamp duty, which are
# themselves taxes.
GST_PCT = 0.18

# Stamp duty: buy-side only, per Indian stamp-duty rules on securities
# transactions (the seller does not pay stamp duty).
STAMP_DUTY_PCT_BUY_SIDE = 0.00015       # 0.015%

# Depository Participant (DP) charges: sell-side only, once per ISIN
# per sell day regardless of quantity (not a per-share charge).
DP_CHARGE_PER_SELL_RS = 20.0
DP_CHARGE_GST_PCT = 0.18

# ---------------------------------------------------------------------
# Slippage / market-impact assumptions -- these are NOT statutory
# rates, they are modeling assumptions for how far the actual fill
# price is likely to differ from the reference price quoted by the
# strategy. Documented as assumptions, not facts, per the project's
# "never fabricate certainty" discipline.
# ---------------------------------------------------------------------
NORMAL_SLIPPAGE_PCT_PER_SIDE = 0.0005    # 5 bps -- ordinary-day fills
GAP_OPEN_EXTRA_SLIPPAGE_PCT = 0.0015     # additional 15 bps when the
                                          # fill happens on a gap open
                                          # (see execution.py)

# ---------------------------------------------------------------------
# Execution simulation
# ---------------------------------------------------------------------
# A signal generated using session T's closing data can only be acted
# on at session T+1's open -- this is the live-trading reality
# (end-of-day scan, next-morning order placement) and is what prevents
# look-ahead bias from leaking into the backtest's fills, independent
# of the signal-generation engines' own as_of discipline.
ENTRY_EXECUTES_AT_NEXT_SESSION_OPEN = True

# If the next session's open has already gapped through the stop or
# target level implied by the prior close, the fill happens at that
# open price (a real gap-fill), not at the theoretical stop/target
# level -- this is "Gap Open Execution" from the M4 spec.
GAP_FILL_AT_OPEN_WHEN_LEVEL_ALREADY_CLEARED = True

# A session with zero recorded volume is treated as a halt/no-trade
# session for that symbol -- an entry that would have executed on such
# a session is recorded as a missed entry, not silently skipped or
# silently filled at a fictitious price.
ZERO_VOLUME_SESSION_IS_A_MISSED_ENTRY = True

# Partial fills: a retail-sized swing position should never need to
# consume a large share of a session's traded volume; if the
# strategy's desired quantity would exceed this fraction of the
# session's actual volume, the fill is capped at this participation
# rate and the remainder is recorded as unfilled (a partial fill), not
# silently assumed away.
MAX_PARTICIPATION_PCT_OF_SESSION_VOLUME = 0.10

# ---------------------------------------------------------------------
# Backtest engine general
# ---------------------------------------------------------------------
DEFAULT_CAPITAL_RS = 1_000_000.0

# Benchmark construction: no real NIFTY 50 / BANK NIFTY / sector index
# history is available in this sandbox (no network access -- see
# Known Limitations), so the benchmark and sector-index inputs the
# Regime Engine and Sector Engine require are built as equal-weight
# proxies from the real constituent daily_ohlcv this project does
# have. This is a disclosed methodology substitution, not fabricated
# data -- every constituent price is real, only the aggregation
# (equal-weight instead of the official float-market-cap weighting)
# is a stand-in. India VIX has no equity-price-derived substitute
# that wouldn't risk being mistaken for real implied volatility, so
# it is left unavailable rather than proxied -- the Regime Engine
# already degrades gracefully (renormalizing the composite score,
# penalizing confidence) when a dimension is unavailable.
BENCHMARK_METHOD = "equal_weight_constituent_proxy"

# ---------------------------------------------------------------------
# Data quality gate (reuses src/data/validation.py's detectors)
# ---------------------------------------------------------------------
# Sessions where a symbol's OHLC is degenerate (open == high == low ==
# close) AND volume is zero are dropped from that symbol's series
# before backtesting -- these are data artifacts (a halt/no-quote
# placeholder), not real trading sessions, and left in place they
# would corrupt indicator calculations (a zero-return "day" that never
# actually traded).
DROP_FLAT_ZERO_VOLUME_SESSIONS = True

# ---------------------------------------------------------------------
# Walk-forward / rolling / expanding window validation
#
# KNOWN LIMITATION: only ~2 years (500 trading sessions) of real
# historical data exist in this sandbox (2024-07-02 to 2026-07-02, no
# network access to backfill further). A proper multi-cycle
# walk-forward validation wants 5-10+ years spanning multiple bull and
# bear regimes -- these window sizes are scaled DOWN to fit the
# available window so the harness is at least exercised end-to-end,
# not because these are the "right" sizes for a production validation
# decision. See Known Limitations in the M4 report.
# ---------------------------------------------------------------------
WF_MIN_TRAIN_DAYS = 150            # ~7 months, smallest usable anchor
WF_TEST_WINDOW_DAYS = 60           # ~3 months per out-of-sample fold
WF_ROLLING_TRAIN_DAYS = 150        # fixed-size rolling window (rolling mode)
WF_STEP_DAYS = 60                  # advance by one test window each fold

# ---------------------------------------------------------------------
# Monte Carlo analysis (trade-level resampling, not price-path
# simulation -- resamples the realized trade P&L sequence with
# replacement, since simulating realistic correlated price paths for
# 50 stocks is a materially harder, separate research problem)
# ---------------------------------------------------------------------
MC_NUM_SIMULATIONS = 2000
MC_CONFIDENCE_LEVELS = (0.05, 0.25, 0.50, 0.75, 0.95)
MC_RUIN_THRESHOLD_DRAWDOWN_PCT = 50.0   # "ruin" defined as equity ever
                                          # falling this far from its
                                          # running peak
MC_RANDOM_SEED = 42                      # deterministic/reproducible

# ---------------------------------------------------------------------
# Sensitivity analysis -- perturb a handful of the most consequential
# src/selection/config.py thresholds by a small amount and re-run the
# full backtest, comparing how much the headline metrics move. The
# objective is measuring robustness, not searching for better values
# -- see sensitivity.py's module docstring.
# ---------------------------------------------------------------------
SENSITIVITY_PERTURBATION_PCTS = (-0.20, -0.10, 0.10, 0.20)
SENSITIVITY_PARAMETERS = (
    "TREND_MIN_ADX",
    "MOMENTUM_RSI_FLOOR",
    "MOMENTUM_RSI_CEILING",
    "RISK_MIN_REWARD_RATIO",
    "MIN_COMPOSITE_SCORE_TO_RANK",
)

# ---------------------------------------------------------------------
# M4.6: Entry Engine feature flag -- purely additive, does not change
# any existing constant above. "V1" is src.selection.engine.
# StockSelectionEngine (Approved, production-stable, unchanged by
# M4.6). "V2" is src.entry_v2.engine.EntryEngineV2 (the M4.5.5 design
# blueprint's implementation, currently in the Phase 1 Prototype stage
# of its own migration plan -- not validated, not approved for live or
# paper trading). Switching engines is configuration only: change this
# constant, or pass entry_engine="V1"/"V2" explicitly to
# BacktestEngine(...); no code edits are required either way. Default
# is "V1" so existing behavior is completely unchanged unless a caller
# opts in to "V2" or "BOTH".
# ---------------------------------------------------------------------
ENTRY_ENGINE = "V1"   # "V1" | "V2" | "BOTH"
VALID_ENTRY_ENGINES = ("V1", "V2", "BOTH")
