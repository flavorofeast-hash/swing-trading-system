"""Relative Strength Acceleration tests -- design blueprint Section 6.
Verifies the cross-sectional universe ranking, that an accelerating
(low-to-rising-rank) stock scores higher than an already-flattening
former leader even when the leader's ABSOLUTE RS level is still
higher (the entire point of the redesign per Finding 1), and the
missing-history handling."""
from src.entry_v2 import config as v2_config
from src.entry_v2 import rs_redesign as v2_rs
from tests.entry_v2.scenario_helpers import dates, rs_acceleration_universe


def test_rank_universe_orders_symbols_by_relative_strength():
    d = dates(260)
    stock_data, bench = rs_acceleration_universe(d)
    as_of = d[-1].date()
    ranks = v2_rs.rank_universe_by_relative_strength(stock_data, bench, as_of)
    assert set(ranks.keys()) == set(stock_data.keys())
    assert all(0.0 <= r <= 100.0 for r in ranks.values())
    # LEADER (outperformed early, flattened late) still ends the
    # window with the single highest absolute RS reading -- rank
    # ordering itself is a straightforward sanity check, independent
    # of the acceleration redesign this module is really about.
    assert ranks["LEADER"] == max(ranks.values())


def test_accelerating_stock_scores_higher_than_a_flattening_former_leader():
    d = dates(260)
    stock_data, bench = rs_acceleration_universe(d)
    as_of = d[-1].date()
    current = v2_rs.rank_universe_by_relative_strength(stock_data, bench, as_of)
    past = v2_rs.rank_universe_by_relative_strength(stock_data, bench, as_of,
                                                      sessions_back=v2_config.RS_RANK_DERIVATIVE_LOOKBACK_DAYS)
    accel = v2_rs.compute_rs_acceleration("ACCEL", current, past)
    leader = v2_rs.compute_rs_acceleration("LEADER", current, past)

    assert accel.available and leader.available
    # This is the entire point of the redesign: ACCEL is rising through
    # the ranks (positive derivative) while LEADER, despite having the
    # higher ABSOLUTE rank throughout, has stopped accelerating
    # (derivative ~0) -- the new score must favor ACCEL, the opposite
    # of what V1's level-based relative_strength_score would do.
    assert accel.rank_derivative > 0
    assert accel.score > leader.score


def test_missing_symbol_from_either_rank_snapshot_is_unavailable_not_fabricated():
    result = v2_rs.compute_rs_acceleration("GHOST", {"A": 50.0}, {"A": 40.0})
    assert result.available is False
    assert result.score == 50.0   # neutral, not a fabricated directional score
    assert result.rank_derivative is None
