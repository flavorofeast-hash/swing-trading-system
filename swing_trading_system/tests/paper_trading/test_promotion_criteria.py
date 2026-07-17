from datetime import date

from src.paper_trading.models import VirtualTrade
from src.paper_trading.promotion_criteria import (
    bootstrap_mean_pnl_ci, evaluate_promotion_criteria, sample_size_progress, win_rate_z_test,
)


def _trade(symbol, net_pnl, win):
    exit_price = 110.0 if win else 90.0
    return VirtualTrade(
        rec_id=f"T:{symbol}", engine="T", symbol=symbol, entry_date=date(2026, 1, 1), entry_price=100.0,
        exit_date=date(2026, 1, 10), exit_price=exit_price, shares=10, exit_reason="TARGET_1" if win else "STOP_LOSS",
        stop_loss_initial=90.0, target_1=110.0, target_2=120.0, target_3=130.0, planned_risk_reward=2.0,
        gross_pnl=net_pnl, entry_costs=0.0, exit_costs=0.0, net_pnl=net_pnl, net_pnl_pct_of_allocation=1.0,
        holding_days=9, sector="IT", regime_at_entry="BULL", composite_score_at_entry=80.0,
        confidence_at_entry=70, capital_at_risk=100.0, partial_fill=False, entry_gap_pct=0.0,
        mae_pct=-1.0, mfe_pct=5.0,
    )


def test_win_rate_z_test_returns_none_for_tiny_samples():
    assert win_rate_z_test([_trade("A", 100, True)], [_trade("B", 100, True)]) is None


def test_win_rate_z_test_computes_reasonable_p_value():
    v1 = [_trade(f"A{i}", -100, False) for i in range(6)] + [_trade(f"A{i}", 100, True) for i in range(4)]
    v2 = [_trade(f"B{i}", 100, True) for i in range(8)] + [_trade(f"B{i}", -100, False) for i in range(2)]
    result = win_rate_z_test(v1, v2)
    assert result is not None
    assert result["p2"] > result["p1"]
    assert 0.0 <= result["p_value"] <= 1.0


def test_bootstrap_ci_none_for_tiny_samples():
    assert bootstrap_mean_pnl_ci([_trade("A", 100, True)], [_trade("B", 100, True)]) is None


def test_bootstrap_ci_reflects_large_consistent_gap():
    v1 = [_trade(f"A{i}", -500, False) for i in range(10)]
    v2 = [_trade(f"B{i}", 500, True) for i in range(10)]
    result = bootstrap_mean_pnl_ci(v1, v2, n_boot=2000)
    assert result is not None
    assert result["observed_diff"] == 1000.0
    assert not result["includes_zero"]


def test_sample_size_progress_uses_binding_smaller_engine():
    sizes = sample_size_progress(n_v1=100, n_v2=40)
    assert sizes[0.80]["current_binding_n"] == 40
    assert sizes[0.80]["remaining"] == 203 - 40


def test_evaluate_promotion_criteria_insufficient_data_for_tiny_sample():
    out = evaluate_promotion_criteria([_trade("A", 100, True)], [_trade("B", 100, True)])
    assert out["stage"].startswith("INSUFFICIENT DATA")


def test_evaluate_promotion_criteria_collecting_when_below_80pct_threshold():
    v1 = [_trade(f"A{i}", -100, False) for i in range(10)]
    v2 = [_trade(f"B{i}", 100, True) for i in range(10)]
    out = evaluate_promotion_criteria(v1, v2)
    assert out["stage"].startswith("COLLECTING")
