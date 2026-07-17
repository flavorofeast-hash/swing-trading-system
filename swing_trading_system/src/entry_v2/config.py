"""Entry Engine V2 configuration -- every tunable number this
implementation uses, following the same single-source-of-truth
discipline as src/selection/config.py. Per the M4.6 mandate, this is
implemented exactly as designed in
docs/M4.5.5_Entry_Model_v2_Design_Blueprint.docx; none of these values
have been tuned or optimized against any backtest result. Validation
(and any resulting recalibration) is explicitly deferred to the Phase
1-7 migration plan in that document -- this is Phase 1 (Prototype)
only.

Entry Engine V2 reuses several V1 thresholds directly (regime/sector
gates, trend/liquidity filters, Risk Engine, daily recommendation cap)
rather than re-deriving them -- those components are Approved /
production-stable per the M4.6 mandate and are explicitly out of scope
for this redesign.
"""
from src.selection import config as sel_config

# ---------------------------------------------------------------------
# Compression Score -- Early Detection Engine (design blueprint Section 4)
# ---------------------------------------------------------------------
COMPRESSION_LOOKBACK_DAYS = 90            # trailing distribution window each percentile is measured against
COMPRESSION_ATR_PERIOD = 14
COMPRESSION_BANDWIDTH_PERIOD = 20         # Bollinger-style basis/band period
COMPRESSION_BANDWIDTH_STDDEV = 2.0
COMPRESSION_RANGE_TIGHTNESS_WINDOW = 10   # close-to-close stdev window
COMPRESSION_PERCENTILE_MAX = 30.0         # a measure counts as "compressed" at/below this percentile
COMPRESSION_MIN_SESSIONS = 3              # must have stayed compressed at least this many consecutive sessions
COMPRESSION_MIN_MEASURES_AGREEING = 2     # of the 3 measures (ATR / bandwidth / range tightness)

# ---------------------------------------------------------------------
# Volume Dry-Up / Volume Expansion (design blueprint Section 5, Model 3.7)
# ---------------------------------------------------------------------
VOLUME_DRYUP_LOOKBACK_DAYS = 15
VOLUME_DRYUP_MIN_SESSIONS = 10            # of the lookback window, at least this many must be below the window's own running average
VOLUME_EXPANSION_LOOKBACK_DAYS = 20
VOLUME_EXPANSION_MIN_RATIO = 1.5          # today's volume vs the trailing average

# ---------------------------------------------------------------------
# Support Retest / Base Formation / Structure (design blueprint Section 5, Model 3.8)
# ---------------------------------------------------------------------
SUPPORT_RETEST_LOOKBACK_DAYS = 20         # window to look for a recent breakout+retest
SUPPORT_RETEST_PRIOR_HIGH_LOOKBACK_DAYS = 60  # window to look back for the level that was broken
SUPPORT_RETEST_TOLERANCE_PCT = 2.0        # price within this % of the broken level counts as a retest
BASE_FORMATION_MIN_COMPRESSED_SESSIONS = 10   # a "base", not just a brief pause
HIGHER_LOW_LOOKBACK_DAYS = 10
HIGHER_LOW_PRIOR_LOOKBACK_DAYS = 30

# ---------------------------------------------------------------------
# Pullback pathway (design blueprint Model 3.1)
# ---------------------------------------------------------------------
PULLBACK_MIN_RETRACEMENT_PCT = 1.0        # must have pulled back at least this much from the recent swing high
PULLBACK_MAX_RETRACEMENT_PCT = 8.0        # a "shallow" retracement ceiling
PULLBACK_SWING_HIGH_LOOKBACK_DAYS = 40

# ---------------------------------------------------------------------
# Relative Strength Acceleration (design blueprint Section 6)
# ---------------------------------------------------------------------
RS_RANK_DERIVATIVE_LOOKBACK_DAYS = 20     # sessions back the "past" rank is measured
RS_ACCELERATION_SCALE = 1.5               # score points per 1 percentile-point of rank change

# ---------------------------------------------------------------------
# Confirmation Engine thresholds (design blueprint Section 5)
# ---------------------------------------------------------------------
BREAKOUT_QUALITY_MIN_SCORE = 60.0         # src.selection.scoring.breakout_quality_score threshold to count as "passed"
MOMENTUM_CONFIRMATION_MIN_SCORE = 50.0    # src.selection.scoring.momentum_score threshold to count as "passed"

# Minimum SUPPORTING confirmations required per pathway, in addition to
# that pathway's one mandatory trigger (volume_expansion for the
# Compression pathway, higher_low for the Pullback pathway) -- mirrors
# V1's ENTRY_MIN_CONFIRMATIONS "tolerate one ambiguous indicator, not a
# genuinely weak setup" spirit.
COMPRESSION_PATHWAY_MIN_SUPPORTING_CONFIRMATIONS = 2   # of {volume_dryup, breakout_quality, base_formation, support_retest}
PULLBACK_PATHWAY_MIN_SUPPORTING_CONFIRMATIONS = 2      # of {higher_high, support_retest, breakout_quality, momentum_confirmation}

# ---------------------------------------------------------------------
# Composite Scoring weights (design blueprint Section 10) -- must sum
# to 1.0. trend and liquidity are deliberately absent (filter-only per
# Section 8); momentum and volume are deliberately absent as weighted
# score inputs (repurposed into the Confirmation Engine / post-entry
# management per Section 10, not entry-scoring inputs).
# ---------------------------------------------------------------------
SCORING_WEIGHTS_V2 = {
    "compression": 0.30,
    "rs_acceleration": 0.25,
    "confirmation_quality": 0.15,
    "sector_strength": 0.15,
    "risk_reward": 0.15,
}
assert abs(sum(SCORING_WEIGHTS_V2.values()) - 1.0) < 1e-9, "SCORING_WEIGHTS_V2 must sum to 1.0"

# Reused, not re-derived: the design blueprint does not call for a new
# quality bar, only a new set of dimensions feeding the same kind of bar.
MIN_COMPOSITE_SCORE_TO_RANK_V2 = sel_config.MIN_COMPOSITE_SCORE_TO_RANK

# ---------------------------------------------------------------------
# Confidence Engine (design blueprint Section 9) -- documented interim
# rule-based formula. NOT a calibrated P(win) model: the design
# blueprint explicitly flags that a fitted model needs materially more
# historical trades than are currently available (~56 in the M4/M4.5
# sample) to calibrate reliably; fitting one is out of scope for this
# implementation phase and is tracked under Known Limitations. This
# formula is deliberately simple and monotonic in the decision-relevant
# V2 dimensions, per Section 9's "Interim Fallback" -- it is NOT an
# indicator count (V1's confidence formula's known weakness per M4.5)
# and has NOT been tuned or fitted against any data.
# ---------------------------------------------------------------------
CONFIDENCE_WEIGHTS_V2 = {
    "compression": 0.40,
    "rs_acceleration": 0.35,
    "confirmation_quality": 0.25,
}
assert abs(sum(CONFIDENCE_WEIGHTS_V2.values()) - 1.0) < 1e-9, "CONFIDENCE_WEIGHTS_V2 must sum to 1.0"
CONFIDENCE_FLOOR_V2 = sel_config.CONFIDENCE_FLOOR
CONFIDENCE_CEILING_V2 = sel_config.CONFIDENCE_CEILING
CONFIDENCE_MISSING_DIMENSION_PENALTY_V2 = sel_config.SCORE_MISSING_DIMENSION_PENALTY

# ---------------------------------------------------------------------
# Daily recommendation cap and expected holding period -- reused
# unchanged from V1 (Portfolio Engine capacity / "quality over
# quantity" policy is out of scope for this redesign).
# ---------------------------------------------------------------------
MAX_DAILY_RECOMMENDATIONS_V2 = sel_config.MAX_DAILY_RECOMMENDATIONS
EXPECTED_HOLDING_PERIOD_DAYS_V2 = sel_config.EXPECTED_HOLDING_PERIOD_DAYS
