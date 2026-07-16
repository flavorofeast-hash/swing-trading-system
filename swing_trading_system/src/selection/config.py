"""Every universe definition, filter threshold, scoring weight, entry
confirmation rule, and risk parameter the Stock Selection Engine uses.

Same discipline as src/regime/config.py: this is the single source of
truth for tunable numbers. src/selection/engine.py, filters.py,
scoring.py, entry.py, and risk.py should never need a literal threshold
edited directly -- only this file.
"""

# ---------------------------------------------------------------------
# Stock universe membership
#
# KNOWN LIMITATION (mirrors the M1 sector-index limitation): this
# sandbox has no network access to NSE/AMFI/exchange constituent
# files, so only NIFTY 50's membership is a real, verified list
# (reused from src/data/data_ingestion.py, itself flagged there as a
# survivorship-biased "today's membership applied retroactively"
# placeholder). NIFTY_NEXT_50 / NIFTY_100 / NIFTY_200 / NIFTY_500 are
# declared as valid universe names so the rest of the engine is built
# against the real interface, but are intentionally left as EMPTY
# lists rather than populated with guessed or stale symbols --
# UniverseBuilder raises a clear, loud warning (never a silent empty
# result mistaken for "no stocks qualified today") when a universe has
# no verified membership. Populating them is a data-sourcing task, not
# a logic task, and is listed under Known Limitations / Future
# Improvements in the M3 design doc.
# ---------------------------------------------------------------------
from src.data.data_ingestion import NIFTY_50_SYMBOLS

UNIVERSE_MEMBERSHIP = {
    "NIFTY_50": [s.replace(".NS", "") for s in NIFTY_50_SYMBOLS],
    "NIFTY_NEXT_50": [],   # not yet sourced -- see Known Limitations
    "NIFTY_100": [],       # not yet sourced -- see Known Limitations
    "NIFTY_200": [],       # not yet sourced -- see Known Limitations
    "NIFTY_500": [],       # not yet sourced -- see Known Limitations
}
VALID_UNIVERSE_NAMES = list(UNIVERSE_MEMBERSHIP.keys()) + ["CUSTOM"]

# ---------------------------------------------------------------------
# Universe exclusion rules
# ---------------------------------------------------------------------
# A stock needs at least this many trading sessions of history before
# any dimension (EMA200, 252-day high/low, etc.) can be trusted.
MIN_HISTORY_DAYS = 210

# Liquidity: average daily turnover (price * volume) over the lookback
# window must clear this Rs. floor. Turnover, not raw volume, because
# a high share-count penny stock and a lower-share-count blue chip can
# have very different real tradability at swing-trade position sizes.
LIQUIDITY_LOOKBACK_DAYS = 20
MIN_AVG_DAILY_TURNOVER_RS = 50_000_000  # Rs. 5 crore/day

# Suspended: if the most recent row in the data is older than this
# many calendar days before as_of, or there have been this many or more
# zero-volume sessions in the recent window, treat the stock as
# suspended/halted rather than merely quiet.
SUSPENSION_STALE_DATA_DAYS = 10
SUSPENSION_ZERO_VOLUME_LOOKBACK = 10
SUSPENSION_MAX_ZERO_VOLUME_DAYS = 3

# Operator-driven / surveillance stocks: NSE publishes ASM/GSM
# surveillance-measure lists, which this sandbox cannot fetch (same
# network restriction as M1/M2). Rather than fabricate a heuristic
# "looks manipulated" classifier from price/volume alone -- which would
# be exactly the kind of unexplainable, unvalidated black-box logic
# the whole project is trying to move away from -- this is modeled as
# an explicit, manually-curated exclude list. Empty by default; ops
# should populate it from NSE's published surveillance lists. See
# Known Limitations.
EXCLUDED_SYMBOLS_MANUAL: set = set()

# ---------------------------------------------------------------------
# Stage 3: Liquidity Filter (reuses MIN_AVG_DAILY_TURNOVER_RS above)
# ---------------------------------------------------------------------
MIN_PRICE_RS = 50.0   # extremely low-priced stocks are dispropotionately
                       # exposed to tick-size and circuit-filter noise

# ---------------------------------------------------------------------
# Stage 4: Trend Filter
# ---------------------------------------------------------------------
TREND_MIN_ADX = 20.0          # a trend must have real strength, not just direction
TREND_EMA_HISTORY_DAYS = 210  # EMA200 needs a full window to be meaningful

# ---------------------------------------------------------------------
# Stage 5: Momentum Filter
# ---------------------------------------------------------------------
# RSI band: below the floor is a stock that may be basing or breaking
# down, not accelerating; above the ceiling is already stretched and
# statistically more likely to mean-revert than continue -- swing
# entries are taken in the middle of the move, not at either extreme.
MOMENTUM_RSI_FLOOR = 50.0
MOMENTUM_RSI_CEILING = 75.0
MOMENTUM_MIN_ROC_21D_PCT = 3.0   # must be genuinely moving, not just drifting

# ---------------------------------------------------------------------
# Stage 6: Volume Confirmation
# ---------------------------------------------------------------------
VOLUME_CONFIRMATION_LOOKBACK_DAYS = 20
VOLUME_CONFIRMATION_MIN_RATIO = 1.3  # today's volume vs the 20-day average

# ---------------------------------------------------------------------
# Stage 7: Relative Strength Filter
#
# Same blended-window construction as src/regime/sector_engine.py's
# relative strength, applied here at the individual-stock level against
# the NIFTY 50 benchmark, so a single sharp week can't flip a stock's
# standing on its own.
# ---------------------------------------------------------------------
RS_WINDOW_WEIGHTS = {21: 0.35, 63: 0.40, 126: 0.25}
RS_MIN_BLENDED_SCORE = 0.0   # must be outperforming the benchmark, not just positive in isolation

# ---------------------------------------------------------------------
# Stage 8: Volatility Filter
#
# ATR as a % of price must sit in a workable band: too low and a stop
# placed at a sane distance barely differs from noise (poor R:R,
# whipsaw-prone); too high and the position size required to keep risk
# constant becomes impractically small, or the stop has to be so wide
# the trade stops being a "swing trade" in any meaningful sense.
# ---------------------------------------------------------------------
VOLATILITY_ATR_PCT_MIN = 1.0
VOLATILITY_ATR_PCT_MAX = 6.0

# ---------------------------------------------------------------------
# Stage 9: Risk Assessment
# ---------------------------------------------------------------------
RISK_MIN_REWARD_RATIO = 2.0     # Target 1 vs initial stop, minimum acceptable
RISK_MAX_RISK_PCT_OF_ENTRY = 8.0  # a stop this far away is too wide regardless of R:R

# ---------------------------------------------------------------------
# Stage 10 / overall: Ranking + daily/weekly quality cap
#
# The explicit "quality over quantity" mandate: 0-3 exceptional trades
# per day, 2-8 per week. MAX_DAILY_RECOMMENDATIONS is the hard cap the
# Ranking Engine enforces after sorting by composite score -- it is not
# a target to fill, "no trade" remains a valid, expected outcome when
# fewer candidates clear every stage.
# ---------------------------------------------------------------------
MAX_DAILY_RECOMMENDATIONS = 3
MIN_COMPOSITE_SCORE_TO_RANK = 70.0   # out of 100 -- a high bar, deliberately

# ---------------------------------------------------------------------
# Sector Approval (Stage 2) -- which src.regime.sector_engine statuses
# a stock's sector must have to proceed. Deliberately excludes NEUTRAL
# by default: quality over quantity means only trading the sectors the
# Sector Engine actively prefers, not merely "not avoiding."
# ---------------------------------------------------------------------
ALLOWED_SECTOR_STATUSES = ("PREFERRED",)

# ---------------------------------------------------------------------
# Scoring Engine weights (must sum to 1.0)
#
# Each dimension is scored 0-100 independently (scoring.py), then
# blended here. Weights reflect how directly each dimension predicts a
# successful swing trade outcome, not popularity.
# ---------------------------------------------------------------------
SCORING_WEIGHTS = {
    "trend": 0.20,                  # primary technical trend strength/alignment
    "momentum": 0.15,               # rate-of-change / RSI positioning
    "volume": 0.10,                 # volume confirmation of the move
    "relative_strength": 0.15,      # outperformance vs NIFTY 50 benchmark
    "sector_strength": 0.10,        # the stock's sector's own Sector Engine rank
    "breakout_quality": 0.10,       # proximity to / quality of a breakout level
    "volatility": 0.05,             # workable ATR% band (not too tame, not too wild)
    "liquidity": 0.05,               # turnover comfortably above the floor, not just passing it
    "risk_reward": 0.10,            # the independently-computed R:R from the Risk Engine
    "institutional_activity": 0.0,  # NOT YET AVAILABLE -- no FII/DII/delivery-%-by-stock
                                     # feed wired up yet (same M1 limitation as the Regime
                                     # Engine). Weight explicitly 0, not silently absent.
    "corporate_events": 0.0,        # NOT YET AVAILABLE -- corporate actions calendar
                                     # exists in the schema (M1) but is not populated with a
                                     # live feed; an unadjusted-for corporate event could
                                     # corrupt a score, so this stays at 0 until it's real.
}
assert abs(sum(SCORING_WEIGHTS.values()) - 1.0) < 1e-9, "SCORING_WEIGHTS must sum to 1.0"

# ---------------------------------------------------------------------
# Entry Engine: final confirmation checklist
#
# Applied to the top-ranked survivors of the filter pipeline, as a last
# "reject weak signals" gate before a candidate becomes a
# recommendation. Each item is an independent boolean; requiring most
# (not all) of them tolerates one indicator being ambiguous without
# tolerating a genuinely weak setup.
# ---------------------------------------------------------------------
ENTRY_CONFIRMATION_ITEMS = (
    "ema_alignment", "breakout_confirmation", "volume_expansion", "atr_workable",
    "adx_trending", "relative_strength_positive", "above_support_resistance_level",
    "sector_confirmation", "market_confirmation",
)
ENTRY_MIN_CONFIRMATIONS = 7  # out of len(ENTRY_CONFIRMATION_ITEMS) == 9

# ---------------------------------------------------------------------
# Risk Engine
# ---------------------------------------------------------------------
ATR_PERIOD = 14
ATR_STOP_MULTIPLIER = 2.0          # volatility-based stop cap
STRUCTURAL_STOP_LOOKBACK_DAYS = 20  # recent swing-low window for the structural stop
STRUCTURAL_STOP_BUFFER_PCT = 0.5    # small buffer below the swing low, as a % of price

# Targets are derived from independent structural resistance levels
# (rolling highs over increasing windows), NEVER as a fixed multiple of
# the stop distance -- that was exactly the audit-flagged bug in the
# legacy MasterScreener (targets = entry + 2*risk / 3*risk / 5*risk,
# which mathematically forces R:R to always be exactly 2.0 regardless
# of the real setup). If a window's high isn't above the prior target,
# an ATR-based fallback extension is used so a target is always
# produced, but the two mechanisms are still computed independently of
# the stop distance, so R:R is a genuine output, not a foregone
# conclusion.
TARGET_WINDOWS_DAYS = (20, 60, 252)
# Used only when a window's structural high isn't above the prior
# target -- i.e. the stock has already cleared all overhead resistance
# in that window (a genuine "blue sky" breakout to a fresh high with
# nothing left to stop it). These are deliberately more generous than
# the stop's ATR_STOP_MULTIPLIER (2.0): a stock with no overhead supply
# left is exactly the setup that should be given room to run, per
# standard breakout-trading practice, not penalized with a timid
# target. (2.0 stop vs a 3.0/5.0/8.0, 0.5/0.3/0.2-weighted target blend
# yields roughly a 2.3 R:R in the fully-blue-sky case -- comfortably
# above RISK_MIN_REWARD_RATIO, while still varying per stock since the
# actual stop is the tighter of the structural and ATR levels, and real
# structural resistance below any of these windows still takes
# precedence over the fallback entirely.)
TARGET_ATR_FALLBACK_MULTIPLIERS = (3.0, 5.0, 8.0)

TRAILING_STOP_ATR_MULTIPLIER = 3.0   # chandelier-style: highest high since entry, minus this many ATRs

# Partial-exit plan used to blend the 3 targets into one "expected
# reward" figure for scoring/reporting purposes only (each target
# remains individually reported; this is not an order-routing
# instruction).
TARGET_EXIT_WEIGHTS = (0.5, 0.3, 0.2)
assert abs(sum(TARGET_EXIT_WEIGHTS) - 1.0) < 1e-9

# Position sizing: risk this % of trading capital per trade, before the
# Regime Engine's position_size_multiplier scales it further down (or,
# in Strong Bull, slightly up).
RISK_PER_TRADE_PCT_OF_CAPITAL = 1.0

# ---------------------------------------------------------------------
# Scoring Engine: per-dimension 0-100 scaling constants. Each is a
# documented, simple, monotonic mapping from a raw indicator value to a
# 0-100 score -- not a fitted or fabricated number. See scoring.py.
# ---------------------------------------------------------------------
BREAKOUT_DISTANCE_SCALE_FACTOR = 4.0   # points lost per 1% below the 52-week high
BREAKOUT_FRESH_HIGH_SCORE = 90.0       # score floor when price just made a fresh local high
LIQUIDITY_SCORE_LOG_BASE = 5.0         # turnover 5x the floor -> ~100; at the floor -> ~50
RISK_REWARD_SCORE_CEILING = 5.0        # an R:R of this or higher scores 100

# ---------------------------------------------------------------------
# Expected holding period (for reporting only, not an exit instruction)
# ---------------------------------------------------------------------
EXPECTED_HOLDING_PERIOD_DAYS = (5, 20)  # a swing trade, not an investment or a scalp

# ---------------------------------------------------------------------
# Confidence (composite-score-based, same spirit as the Regime Engine's
# confidence formula): distance above the quality bar, penalized for
# missing scoring dimensions and for entry-confirmation shortfalls.
# ---------------------------------------------------------------------
SCORE_MISSING_DIMENSION_PENALTY = 0.85   # multiplicative, per missing scoring dimension
ENTRY_CONFIRMATION_PENALTY_PER_MISS = 0.95  # multiplicative, per failed (but still-passing) confirmation item
CONFIDENCE_FLOOR = 20
CONFIDENCE_CEILING = 100

# ---------------------------------------------------------------------
# Sector membership map -- reused from the sector tagging already used
# elsewhere in this codebase (auto_alert.py's diversification check),
# centralized here as the one place it's defined. Covers NIFTY 50 only,
# consistent with UNIVERSE_MEMBERSHIP's current real coverage; symbols
# without an entry are treated as "sector unknown" (Stage 2 treats an
# unknown sector as a Sector Weakness rejection when the Sector Engine
# ranking is otherwise available, since a stock this engine can't map
# to a sector can't be sector-approved).
# ---------------------------------------------------------------------
SYMBOL_SECTOR_MAP = {
    "RELIANCE": "Energy", "ADANIENT": "Diversified", "ADANIPORTS": "Logistics",
    "APOLLOHOSP": "Healthcare", "DRREDDY": "Pharma", "SHRIRAMFIN": "Finance",
    "SBIN": "Bank", "BAJFINANCE": "Finance", "ASIANPAINT": "Consumer",
    "NESTLEIND": "FMCG", "INDUSINDBK": "Bank", "HDFCBANK": "Bank",
    "ICICIBANK": "Bank", "KOTAKBANK": "Bank", "AXISBANK": "Bank",
    "TCS": "IT", "INFY": "IT", "HCLTECH": "IT", "WIPRO": "IT", "TECHM": "IT",
    "MARUTI": "Auto", "TATAMOTORS": "Auto", "BAJAJ-AUTO": "Auto", "HEROMOTOCO": "Auto", "EICHERMOT": "Auto",
    "ITC": "FMCG", "HINDUNILVR": "FMCG", "BRITANNIA": "FMCG",
    "LT": "Infra", "POWERGRID": "Infra", "NTPC": "Infra",
    "ONGC": "Energy", "COALINDIA": "Energy", "BPCL": "Energy",
    "TITAN": "Consumer", "TATASTEEL": "Metal", "JSWSTEEL": "Metal", "HINDALCO": "Metal",
    "GRASIM": "Diversified", "ULTRACEMCO": "Cement", "UPL": "Chemicals",
    "SUNPHARMA": "Pharma", "CIPLA": "Pharma", "DIVISLAB": "Pharma",
    "BAJAJFINSV": "Finance", "TATACONSUM": "FMCG", "SBILIFE": "Finance", "HDFCLIFE": "Finance",
}
