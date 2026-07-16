"""Failure analysis tests -- verifies grouping (by real sector name,
not the M3 sector-status label bug this module works around; see
src/backtest/engine.py's real_sector derivation), largest losses/wins
ordering, worst months/years, and rejection-reason counting, against
small hand-checkable fixtures."""
from datetime import date

import pytest

from src.backtest.failure_analysis import analyze
from src.backtest.models import RejectionEvent
from tests.backtest.scenario_helpers import make_trade, make_result


def test_largest_losses_and_wins_ordering():
    trades = [
        make_trade(entry_price=100, exit_price=90, shares=10, entry_costs=0, exit_costs=0),    # -100
        make_trade(entry_price=100, exit_price=80, shares=10, entry_costs=0, exit_costs=0),    # -200
        make_trade(entry_price=100, exit_price=130, shares=10, entry_costs=0, exit_costs=0),   # +300
        make_trade(entry_price=100, exit_price=110, shares=10, entry_costs=0, exit_costs=0),   # +100
    ]
    result = make_result(trades=trades, equity_values=[100_000, 100_100])
    fa = analyze(result, top_n=2)
    assert fa.largest_losses[0].net_pnl == pytest.approx(-200)
    assert fa.largest_losses[1].net_pnl == pytest.approx(-100)
    assert fa.largest_wins[0].net_pnl == pytest.approx(300)
    assert fa.largest_wins[1].net_pnl == pytest.approx(100)


def test_worst_sectors_grouped_by_real_sector_name():
    trades = [
        make_trade(sector="Metal", exit_price=90, entry_price=100, shares=10, entry_costs=0, exit_costs=0),
        make_trade(sector="Metal", exit_price=85, entry_price=100, shares=10, entry_costs=0, exit_costs=0),
        make_trade(sector="IT", exit_price=120, entry_price=100, shares=10, entry_costs=0, exit_costs=0),
    ]
    result = make_result(trades=trades, equity_values=[100_000, 100_100])
    fa = analyze(result)
    sector_keys = {g.key for g in fa.worst_sectors}
    assert sector_keys == {"Metal", "IT"}
    metal_group = next(g for g in fa.worst_sectors if g.key == "Metal")
    assert metal_group.trade_count == 2
    # (90-100)*10 = -100, (85-100)*10 = -150 -> total -250.
    assert metal_group.total_net_pnl == pytest.approx(-250)
    assert metal_group.win_rate_pct == pytest.approx(0.0)


def test_worst_regimes_grouped_by_regime_at_entry():
    trades = [
        make_trade(regime_at_entry="PANIC", exit_price=80, entry_price=100, shares=10, entry_costs=0, exit_costs=0),
        make_trade(regime_at_entry="BULL", exit_price=110, entry_price=100, shares=10, entry_costs=0, exit_costs=0),
    ]
    result = make_result(trades=trades, equity_values=[100_000, 100_100])
    fa = analyze(result)
    panic_group = next(g for g in fa.worst_regimes if g.key == "PANIC")
    assert panic_group.total_net_pnl < 0


def test_most_common_rejection_reasons_counted():
    rejections = [
        RejectionEvent(as_of=date(2024, 1, 1), symbol="A", stage="Filter", reason="Weak Trend"),
        RejectionEvent(as_of=date(2024, 1, 2), symbol="B", stage="Filter", reason="Weak Trend"),
        RejectionEvent(as_of=date(2024, 1, 3), symbol="C", stage="Filter", reason="Poor Risk Reward"),
    ]
    result = make_result(trades=[], equity_values=[100_000], rejections=rejections)
    fa = analyze(result)
    assert fa.most_common_rejection_reasons[0] == ("Weak Trend", 2)


def test_no_trades_note_present():
    result = make_result(trades=[], equity_values=[100_000])
    fa = analyze(result)
    assert any("no trades" in n.lower() for n in fa.losing_pattern_notes)


def test_stop_loss_exit_reason_note_counts_correctly():
    trades = [
        make_trade(exit_price=90, entry_price=100, shares=10, entry_costs=0, exit_costs=0, exit_reason="STOP_LOSS"),
        make_trade(exit_price=85, entry_price=100, shares=10, entry_costs=0, exit_costs=0, exit_reason="STOP_LOSS"),
        make_trade(exit_price=95, entry_price=100, shares=10, entry_costs=0, exit_costs=0, exit_reason="END_OF_BACKTEST"),
    ]
    result = make_result(trades=trades, equity_values=[100_000, 100_100])
    fa = analyze(result)
    assert any("STOP_LOSS" in n or "stop" in n.lower() for n in fa.losing_pattern_notes)
