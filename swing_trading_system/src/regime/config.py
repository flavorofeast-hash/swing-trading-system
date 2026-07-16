"""Every weight, threshold, and rule the Market Regime Engine uses.

This is the single source of truth so the engine has no magic numbers
buried in logic -- every constant lives here with a stated reason. If
you're tuning the engine, this is the only file that should change;
src/regime/engine.py and indicators.py should never need a literal
number edited directly.
"""

# ---------------------------------------------------------------------
# Composite Market Health Score weights (must sum to 1.0)
#
# Each dimension answers a genuinely different question; the weight
# reflects how directly and how reliably it answers "is the market
# favorable for new long swing trades", not popularity.
# ---------------------------------------------------------------------
DIMENSION_WEIGHTS = {
    # Primary trend of the benchmark index itself. Largest weight
    # because it is the most direct, least noisy read of direction.
    "nifty_trend": 0.25,

    # Bank Nifty confirmation. Financials are ~35% of NIFTY 50's own
    # weight, so a Bank Nifty vs NIFTY divergence is historically an
    # early warning of broad weakness before the headline index shows
    # it -- this is a confirmation signal, not a second trend read,
    # hence a smaller weight than nifty_trend.
    "banknifty_trend": 0.10,

    # India VIX. An independent axis from trend -- a strong uptrend can
    # carry elevated volatility (euphoric/late-stage rallies) and a
    # sideways market can be calm or nervous. Weighted high because
    # volatility spikes have historically preceded or accompanied most
    # significant drawdowns in this market.
    "vix": 0.15,

    # % of the liquid universe above its 50/200-day averages. Guards
    # against an index rally driven by a handful of large caps while
    # most stocks are actually falling -- exactly the failure mode a
    # single-index view misses.
    "breadth": 0.15,

    # Advance/decline ratio. Faster-moving than the 50/200 DMA breadth
    # stat above; captures short-term participation shifts sooner.
    "advance_decline": 0.10,

    # New-52-week-highs vs new-52-week-lows across the universe.
    # Expanding new highs = healthy leadership; expanding new lows =
    # deterioration, often visible before the index itself rolls over.
    "new_high_low": 0.10,

    # Advancing volume vs declining volume across the universe.
    # Confirms whether money is flowing into strength or weakness.
    # Lower weight because day-to-day volume is the noisiest of these
    # inputs.
    "volume_breadth": 0.05,

    # Rate of change of the index itself -- captures acceleration or
    # deceleration of the primary trend, independent of its current
    # level.
    "momentum": 0.10,

    # FII/DII net flows. NOT YET AVAILABLE (M1 known limitation -- no
    # data source wired up). Weight is explicitly 0 rather than
    # substituting a fabricated neutral value; when a real feed exists,
    # give this a real weight and rebalance the others down
    # proportionally. Left in this dict (at 0) so the gap is visible
    # here, not silently absent.
    "institutional_activity": 0.0,
}
assert abs(sum(DIMENSION_WEIGHTS.values()) - 1.0) < 1e-9, "DIMENSION_WEIGHTS must sum to 1.0"

# ---------------------------------------------------------------------
# Composite score -> base regime bands (0-100 scale)
# ---------------------------------------------------------------------
SCORE_BANDS = [
    ("STRONG_BULL", 78, 100),
    ("BULL", 62, 78),
    ("NEUTRAL", 45, 62),   # refined to SIDEWAYS below when trend strength is low
    ("WEAK_BEAR", 30, 45),
    ("STRONG_BEAR", 0, 30),
]

# Within the NEUTRAL band, relabel SIDEWAYS when the index itself has
# no directional conviction: low ADX (weak/no trend) and a tight
# recent trading range.
SIDEWAYS_ADX_MAX = 15
SIDEWAYS_RANGE_PCT_MAX = 5.0   # (20-day high - 20-day low) / midpoint, as a percent

# ---------------------------------------------------------------------
# VIX scoring bands (piecewise-linear interpolation between these
# points -- avoids an artificial score jump right at a boundary).
# Format: (vix_level, score_at_that_level), descending score as VIX rises.
# ---------------------------------------------------------------------
VIX_SCORE_POINTS = [
    (10, 100), (13, 90), (15, 75), (20, 55), (25, 35), (30, 15), (40, 0),
]

# ---------------------------------------------------------------------
# Panic trigger -- checked FIRST, immediately (no hysteresis delay to
# enter Panic; a crash is exactly the situation where a 1-2 day
# confirmation delay would be actively harmful). Any one condition is
# sufficient.
# ---------------------------------------------------------------------
PANIC_VIX_THRESHOLD = 30.0
PANIC_SINGLE_DAY_DECLINE_PCT = -3.0     # NIFTY close-to-close
PANIC_BREADTH_COLLAPSE_PCT = 10.0       # advancing / (advancing+declining) below this %

# ---------------------------------------------------------------------
# Distribution overlay -- only evaluated when the base band would
# otherwise be STRONG_BULL or BULL. Institutional selling under the
# surface of an still-technically-uptrending index.
# ---------------------------------------------------------------------
DISTRIBUTION_DAY_WINDOW = 25          # rolling sessions
DISTRIBUTION_DAY_MIN_COUNT = 5        # >= this many distribution days in the window
DISTRIBUTION_BREADTH_DROP_WINDOW = 10  # sessions
DISTRIBUTION_BREADTH_DROP_POINTS = 10  # breadth score must have fallen by >= this many points

# A "distribution day": index down more than this %, on volume higher
# than the prior session -- the standard definition used across
# institutional trend-following practice.
DISTRIBUTION_DAY_MIN_DECLINE_PCT = -0.2

# ---------------------------------------------------------------------
# Accumulation overlay -- only evaluated when the base band would
# otherwise be WEAK_BEAR, STRONG_BEAR, or NEUTRAL. A basing pattern
# after a decline, with improving conditions.
# ---------------------------------------------------------------------
ACCUMULATION_SCORE_IMPROVEMENT_WINDOW = 10   # sessions
ACCUMULATION_SCORE_IMPROVEMENT_POINTS = 8    # composite score must have risen by >= this many points
ACCUMULATION_RANGE_PCT_MAX = 8.0             # 20-day range tightening, similar spirit to SIDEWAYS_RANGE_PCT_MAX

# ---------------------------------------------------------------------
# Recovery overlay -- only evaluated when STRONG_BEAR or PANIC was the
# *official* (post-hysteresis) regime within this many sessions, and
# the composite score has since climbed back to at least the NEUTRAL
# band. A deliberately cautious, reduced-size transitional state.
# ---------------------------------------------------------------------
RECOVERY_LOOKBACK_DAYS = 15
RECOVERY_MIN_SCORE = 45   # must reach at least the bottom of the NEUTRAL band

# ---------------------------------------------------------------------
# High Volatility overlay -- only relabels the regime when the base
# band is NEUTRAL or SIDEWAYS (no strong directional signal to
# preserve). If the base regime is clearly bullish or bearish, elevated
# VIX instead reduces confidence and the risk multiplier rather than
# overriding the direction -- see engine.py.
# ---------------------------------------------------------------------
HIGH_VOL_VIX_MIN = 20.0   # above this (and below PANIC_VIX_THRESHOLD) triggers the overlay

# ---------------------------------------------------------------------
# Hysteresis / transition smoothing
# ---------------------------------------------------------------------
CONFIRMATION_DAYS = 2          # a new raw regime must persist this many sessions to become official
PANIC_CONFIRMATION_DAYS = 1    # entering Panic is immediate; EXITING Panic still uses CONFIRMATION_DAYS

# ---------------------------------------------------------------------
# Confidence score adjustments
# ---------------------------------------------------------------------
NIFTY_BANKNIFTY_DIVERGENCE_PENALTY = 0.85   # applied when the two trend scores disagree sharply
TREND_VIX_CONTRADICTION_PENALTY = 0.90       # e.g. STRONG_BULL band with VIX already elevated
MISSING_DIMENSION_PENALTY = 0.80             # multiplicative, applied once per missing input dimension
CONFIDENCE_FLOOR = 20
CONFIDENCE_CEILING = 100

# ---------------------------------------------------------------------
# Per-regime trading rules. These are the ONLY place trading_bias,
# exposure, sizing, and position-count limits are defined -- the
# engine looks them up, it does not compute them ad hoc. Values below
# are documented starting points grounded in standard risk-scaling
# practice; M4's walk-forward backtest is what will calibrate them
# against real data, not this design step (which has no real data to
# fit against yet -- see M1 known limitations).
# ---------------------------------------------------------------------
REGIME_RULES = {
    "STRONG_BULL": dict(
        trading_bias="LONG_AGGRESSIVE", max_exposure_pct=85, position_size_multiplier=1.3,
        max_positions=10, allow_new_buys=True, capital_preservation=False,
        description="Established uptrend, strong breadth, calm volatility. Full risk appetite.",
    ),
    "BULL": dict(
        trading_bias="LONG", max_exposure_pct=75, position_size_multiplier=1.0,
        max_positions=10, allow_new_buys=True, capital_preservation=False,
        description="Healthy uptrend with normal participation. Standard risk.",
    ),
    "NEUTRAL": dict(
        trading_bias="NEUTRAL", max_exposure_pct=55, position_size_multiplier=0.8,
        max_positions=7, allow_new_buys=True, capital_preservation=False,
        description="No clear directional edge. Selective entries only, reduced size.",
    ),
    "SIDEWAYS": dict(
        trading_bias="NEUTRAL", max_exposure_pct=45, position_size_multiplier=0.6,
        max_positions=5, allow_new_buys=True, capital_preservation=False,
        description="Range-bound, low trend strength. High conviction bar, small size.",
    ),
    "ACCUMULATION": dict(
        trading_bias="LONG_SELECTIVE", max_exposure_pct=50, position_size_multiplier=0.7,
        max_positions=6, allow_new_buys=True, capital_preservation=False,
        description="Basing after a decline; improving breadth and falling VIX. Early, cautious re-entry.",
    ),
    "DISTRIBUTION": dict(
        trading_bias="REDUCE", max_exposure_pct=40, position_size_multiplier=0.5,
        max_positions=4, allow_new_buys=False, capital_preservation=False,
        description="Index still near highs but breadth deteriorating / distribution days piling up. No new longs, trim into strength.",
    ),
    "WEAK_BEAR": dict(
        trading_bias="DEFENSIVE", max_exposure_pct=35, position_size_multiplier=0.5,
        max_positions=4, allow_new_buys=True, capital_preservation=False,
        description="Below short-term trend but not a confirmed breakdown. Only the highest-conviction setups.",
    ),
    "RECOVERY": dict(
        trading_bias="LONG_CAUTIOUS", max_exposure_pct=45, position_size_multiplier=0.6,
        max_positions=5, allow_new_buys=True, capital_preservation=False,
        description="Climbing back from Strong Bear/Panic. Selective re-entry, reduced size until confirmed.",
    ),
    "STRONG_BEAR": dict(
        trading_bias="CASH", max_exposure_pct=15, position_size_multiplier=0.25,
        max_positions=2, allow_new_buys=False, capital_preservation=True,
        description="Confirmed downtrend, weak breadth. No new longs; capital preservation active.",
    ),
    "HIGH_VOLATILITY": dict(
        trading_bias="NEUTRAL_CAUTIOUS", max_exposure_pct=40, position_size_multiplier=0.5,
        max_positions=4, allow_new_buys=True, capital_preservation=False,
        description="Elevated VIX without a clear trend. Very selective, smaller size, wider stops assumed.",
    ),
    "PANIC": dict(
        trading_bias="CASH", max_exposure_pct=0, position_size_multiplier=0.0,
        max_positions=0, allow_new_buys=False, capital_preservation=True,
        description="Crash-level VIX, single-day decline, or breadth collapse. No new trades; defensive exit only.",
    ),
}

ALL_REGIMES = list(REGIME_RULES.keys())
