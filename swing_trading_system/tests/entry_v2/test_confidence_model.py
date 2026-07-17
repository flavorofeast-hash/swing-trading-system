"""Confidence Engine tests -- design blueprint Section 9. Verifies the
interim rule-based formula is monotonic in each of its three inputs,
bounded to [CONFIDENCE_FLOOR_V2, CONFIDENCE_CEILING_V2], and correctly
penalized by missing dimensions -- exactly the properties an
indicator-count formula (V1's known weakness) does NOT guarantee."""
from src.entry_v2 import config as v2_config
from src.entry_v2.confidence_model import compute_confidence


def test_confidence_increases_monotonically_with_each_input():
    base = compute_confidence(50.0, 50.0, 50.0)
    higher_compression = compute_confidence(90.0, 50.0, 50.0)
    higher_rs = compute_confidence(50.0, 90.0, 50.0)
    higher_confirmation = compute_confidence(50.0, 50.0, 90.0)
    assert higher_compression > base
    assert higher_rs > base
    assert higher_confirmation > base


def test_confidence_bounded_by_floor_and_ceiling():
    assert compute_confidence(0.0, 0.0, 0.0) >= v2_config.CONFIDENCE_FLOOR_V2
    assert compute_confidence(100.0, 100.0, 100.0) <= v2_config.CONFIDENCE_CEILING_V2
    assert compute_confidence(100.0, 100.0, 100.0) == v2_config.CONFIDENCE_CEILING_V2


def test_missing_dimensions_penalize_confidence():
    no_penalty = compute_confidence(80.0, 80.0, 80.0, missing_dimension_count=0)
    with_penalty = compute_confidence(80.0, 80.0, 80.0, missing_dimension_count=2)
    assert with_penalty < no_penalty
    assert with_penalty >= v2_config.CONFIDENCE_FLOOR_V2


def test_confidence_is_not_a_raw_indicator_count():
    """The exact failure mode M4.5 found in V1's confidence formula:
    a formula that just counts how many things are true, rather than
    weighting how STRONG each input is. Two very different input
    profiles that would tie under a naive count must not necessarily
    tie here."""
    profile_a = compute_confidence(compression_score=95.0, rs_acceleration_score=10.0, confirmation_quality_score=10.0)
    profile_b = compute_confidence(compression_score=40.0, rs_acceleration_score=40.0, confirmation_quality_score=40.0)
    assert profile_a != profile_b
