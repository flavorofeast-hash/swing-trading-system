"""Tests for src/trade_performance.py -- the Trade Performance Analytics
module. Covers the pure classification/statistics logic directly (no
filesystem or database needed for these), plus the append-only,
retry-safe history CSV behavior in isolation via monkeypatched paths,
following the same tmp_path/monkeypatch pattern tests/test_ingestion_upsert.py
already uses for isolating writes from the real database/reports dir.
"""
from datetime import date

import src.trade_performance as tp


def _rec(**overrides):
    base = dict(symbol="TEST.NS", date="2026-07-20", master_score=30, setup_type="multi",
                entry_price=100.0, stop_loss=90.0, target_1=120.0, target_2=130.0, target_3=150.0)
    base.update(overrides)
    return base


# ---------------------------------------------------------------------
# evaluate_recommendation() -- outcome classification
# ---------------------------------------------------------------------
def test_no_trade_when_entry_never_triggers():
    r = tp.evaluate_recommendation(_rec(), {"open": 98, "high": 99, "low": 97, "close": 98.5}, date(2026, 7, 21))
    assert r.outcome == "NO_TRADE"
    assert not r.entry_triggered
    assert r.risk_multiple is None


def test_no_trade_when_no_ohlc_data():
    r = tp.evaluate_recommendation(_rec(), None, date(2026, 7, 21))
    assert r.outcome == "NO_TRADE"


def test_loss_when_stop_hit_after_trigger():
    r = tp.evaluate_recommendation(_rec(), {"open": 101, "high": 102, "low": 88, "close": 91}, date(2026, 7, 21))
    assert r.outcome == "LOSS"
    assert r.entry_triggered and r.stop_hit
    assert r.exit_price == 90.0
    assert r.risk_multiple == -1.0


def test_win_at_target_1():
    r = tp.evaluate_recommendation(_rec(), {"open": 101, "high": 121, "low": 99, "close": 119}, date(2026, 7, 21))
    assert r.outcome == "WIN"
    assert r.target1_hit and not r.target2_hit
    assert r.exit_price == 120.0
    assert r.risk_multiple == 2.0


def test_win_prices_at_furthest_target_reached():
    r = tp.evaluate_recommendation(_rec(), {"open": 101, "high": 155, "low": 99, "close": 151}, date(2026, 7, 21))
    assert r.outcome == "WIN"
    assert r.target1_hit and r.target2_hit and r.target3_hit
    assert r.exit_price == 150.0
    assert r.risk_multiple == 5.0


def test_open_when_triggered_but_no_stop_or_target():
    r = tp.evaluate_recommendation(_rec(), {"open": 101, "high": 105, "low": 99, "close": 103}, date(2026, 7, 21))
    assert r.outcome == "OPEN"
    assert r.exit_price == 103.0  # marked to today's close
    assert r.holding_days == 1


def test_stop_takes_priority_over_target_same_session():
    """Conservative convention (matches src/backtest/execution.py's
    simulate_exit()): if a session's range spans both the stop and a
    target, the stop is assumed to have been hit first."""
    r = tp.evaluate_recommendation(_rec(), {"open": 101, "high": 125, "low": 85, "close": 90}, date(2026, 7, 21))
    assert r.outcome == "LOSS"
    assert r.stop_hit and not r.target1_hit


# ---------------------------------------------------------------------
# compute_daily_statistics()
# ---------------------------------------------------------------------
def test_daily_statistics_mixed_outcomes():
    trades = [
        tp.evaluate_recommendation(_rec(symbol="A"), {"open": 101, "high": 121, "low": 99, "close": 119}, date(2026, 7, 21)),  # WIN +2R
        tp.evaluate_recommendation(_rec(symbol="B"), {"open": 101, "high": 102, "low": 88, "close": 91}, date(2026, 7, 21)),   # LOSS -1R
        tp.evaluate_recommendation(_rec(symbol="C"), {"open": 101, "high": 105, "low": 99, "close": 103}, date(2026, 7, 21)),  # OPEN
        tp.evaluate_recommendation(_rec(symbol="D"), {"open": 98, "high": 99, "low": 97, "close": 98.5}, date(2026, 7, 21)),   # NO_TRADE
    ]
    stats = tp.compute_daily_statistics(trades)
    assert stats["recommendations"] == 4
    assert stats["triggered"] == 3
    assert stats["wins"] == 1
    assert stats["losses"] == 1
    assert stats["open_trades"] == 1
    assert stats["no_trades"] == 1
    assert stats["win_rate_pct"] == 50.0
    assert stats["average_r"] == 0.5  # (2 + -1) / 2
    assert stats["profit_factor"] == 2.0  # 2 / 1


def test_daily_statistics_empty():
    stats = tp.compute_daily_statistics([])
    assert stats["recommendations"] == 0
    assert stats["win_rate_pct"] == 0.0
    assert stats["profit_factor"] == 0.0


# ---------------------------------------------------------------------
# History CSV -- append-only, header-once, retry-safe (isolated via
# monkeypatched paths so this never touches the real reports/ dir).
# ---------------------------------------------------------------------
def _isolate_reports_dir(monkeypatch, tmp_path):
    csv_path = tmp_path / "performance_history.csv"
    monkeypatch.setattr(tp, "REPORTS_DIR", tmp_path)
    monkeypatch.setattr(tp, "HISTORY_CSV_PATH", csv_path)
    return csv_path


def test_history_csv_appends_without_overwriting(monkeypatch, tmp_path):
    csv_path = _isolate_reports_dir(monkeypatch, tmp_path)
    day1 = [tp.evaluate_recommendation(_rec(symbol="A"), {"open": 101, "high": 105, "low": 99, "close": 103}, date(2026, 7, 21))]
    day2 = [tp.evaluate_recommendation(_rec(symbol="B"), {"open": 101, "high": 105, "low": 99, "close": 103}, date(2026, 7, 22))]

    tp._append_to_history_csv(day1, date(2026, 7, 21))
    tp._append_to_history_csv(day2, date(2026, 7, 22))

    text = csv_path.read_text()
    assert text.count("eval_date,rec_date") == 1  # header written exactly once
    assert "2026-07-21" in text and "2026-07-22" in text


def test_history_csv_retry_safe_same_day_not_duplicated(monkeypatch, tmp_path):
    csv_path = _isolate_reports_dir(monkeypatch, tmp_path)
    trades = [tp.evaluate_recommendation(_rec(symbol="A"), {"open": 101, "high": 105, "low": 99, "close": 103}, date(2026, 7, 21))]

    tp._append_to_history_csv(trades, date(2026, 7, 21))
    tp._append_to_history_csv(trades, date(2026, 7, 21))  # simulated retry, same day

    lines = [l for l in csv_path.read_text().splitlines() if l.strip()]
    assert len(lines) == 2  # header + exactly one data row, not two


# ---------------------------------------------------------------------
# run_daily_performance_evaluation() -- graceful degradation
# ---------------------------------------------------------------------
def test_no_prior_screening_file_is_not_an_error(monkeypatch, tmp_path):
    monkeypatch.setattr(tp, "REPORTS_DIR", tmp_path)
    monkeypatch.setattr(tp, "HISTORY_CSV_PATH", tmp_path / "performance_history.csv")
    # No screening_*.json files exist in tmp_path -- day-one scenario.
    monkeypatch.setattr(tp, "_generate_downstream_reports", lambda report, eval_date: None)
    report = tp.run_daily_performance_evaluation(as_of=date(2026, 7, 21))
    assert report["status"] == "NO_PRIOR_RECOMMENDATIONS"
    assert report["statistics"]["recommendations"] == 0
