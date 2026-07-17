"""Confidence Engine -- Entry Engine V2 (design blueprint Section 9).
Interim, documented, rule-based formula: a small monotonic weighted
sum of the decision-relevant V2 dimensions (compression depth, RS
acceleration, confirmation quality) -- deliberately NOT an indicator
count (V1's confidence formula's known weakness per M4.5: the 70+
confidence bucket underperformed the 50-69 bucket in that sample) and
NOT a fitted/calibrated probability model. Section 9 explicitly flags
that a fitted P(win) model needs materially more historical trades
than are currently available to calibrate reliably; building one is
out of scope for this implementation phase (see Known Limitations in
the M4.6 completion report) and is deferred to the Phase 1-7 migration
plan's later validation phases.
"""
from src.entry_v2 import config as v2_config


def compute_confidence(compression_score: float, rs_acceleration_score: float,
                        confirmation_quality_score: float, missing_dimension_count: int = 0) -> int:
    base = (v2_config.CONFIDENCE_WEIGHTS_V2["compression"] * compression_score +
            v2_config.CONFIDENCE_WEIGHTS_V2["rs_acceleration"] * rs_acceleration_score +
            v2_config.CONFIDENCE_WEIGHTS_V2["confirmation_quality"] * confirmation_quality_score)
    base *= (v2_config.CONFIDENCE_MISSING_DIMENSION_PENALTY_V2 ** missing_dimension_count)
    return int(max(v2_config.CONFIDENCE_FLOOR_V2, min(v2_config.CONFIDENCE_CEILING_V2, round(base))))
