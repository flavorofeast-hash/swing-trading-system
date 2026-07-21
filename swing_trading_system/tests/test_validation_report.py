"""Tests for src/validation_report.py -- the v2.0.0 self-validation
report generator. Isolated from the real reports/ dir via the same
monkeypatch-the-module-constant pattern tests/test_trade_performance.py
already uses (REPORTS_DIR/HISTORY_CSV_PATH), following the RC2-audit
lesson that generator functions must accept/patch their *own* module's
binding -- not a different module's independent import of the same
name -- to actually take effect.
"""
import json

import src.validation_report as vr


def _isolate(monkeypatch, tmp_path):
    monkeypatch.setattr(vr, "REPORTS_DIR", tmp_path)
    monkeypatch.setattr(vr, "VALIDATION_REPORT_PATH", tmp_path / "validation_report.json")
    return tmp_path


def _write_all_expected_files(tmp_path, eval_date="2026_07_21"):
    (tmp_path / "daily_run_latest.json").write_text(json.dumps({"a": 1}))
    (tmp_path / "screening_latest.json").write_text(json.dumps({"b": 2}))
    (tmp_path / "trade_performance_latest.json").write_text(json.dumps({"c": 3}))
    (tmp_path / "performance_history.csv").write_text("eval_date,rec_date\n2026-07-21,2026-07-20\n")
    (tmp_path / f"Performance_Report_{eval_date}.xlsx").write_bytes(b"0" * 2000)
    (tmp_path / "performance_dashboard.html").write_text("<html>" + "x" * 2000 + "</html>")
    (tmp_path / "system_health.json").write_text(json.dumps({"d": 4}))


def test_all_subsystems_healthy_yields_overall_pass(monkeypatch, tmp_path):
    _isolate(monkeypatch, tmp_path)
    _write_all_expected_files(tmp_path)

    report = vr.generate_validation_report(
        run_status="SUCCESS",
        elapsed_seconds=17.3,
        steps={"Market Data Updated": True, "Screening Completed": True},
        update_summary={"processed": 50, "succeeded": 50, "failed": 0},
        perf_report={
            "status": "OK",
            "excel_report_path": str(tmp_path / "Performance_Report_2026_07_21.xlsx"),
            "html_dashboard_path": str(tmp_path / "performance_dashboard.html"),
        },
        notify_result={"attempted": {"telegram": True}, "sent_via": "telegram"},
        health_ok=True,
    )

    assert report["overall_status"] == "PASS"
    assert report["files_missing"] == []
    assert all(c["status"] == "PASS" for c in report["checks"].values())
    assert (tmp_path / "validation_report.json").exists()
    on_disk = json.loads((tmp_path / "validation_report.json").read_text())
    assert on_disk["overall_status"] == "PASS"


def test_missing_excel_and_html_are_reported_as_missing_and_fail(monkeypatch, tmp_path):
    _isolate(monkeypatch, tmp_path)
    # Everything except the Excel/HTML outputs.
    (tmp_path / "daily_run_latest.json").write_text(json.dumps({"a": 1}))
    (tmp_path / "screening_latest.json").write_text(json.dumps({"b": 2}))
    (tmp_path / "trade_performance_latest.json").write_text(json.dumps({"c": 3}))
    (tmp_path / "performance_history.csv").write_text("eval_date,rec_date\n2026-07-21,2026-07-20\n")
    (tmp_path / "system_health.json").write_text(json.dumps({"d": 4}))

    report = vr.generate_validation_report(
        run_status="PARTIAL",
        elapsed_seconds=5.0,
        steps={"Screening Completed": True},
        update_summary={"processed": 50, "succeeded": 50, "failed": 0},
        perf_report={"status": "OK"},  # status OK but files never actually written
        notify_result={"attempted": {}, "sent_via": None},
        health_ok=True,
    )

    assert "Performance_Report_<date>.xlsx" in report["files_missing"]
    assert "performance_dashboard.html" in report["files_missing"]
    assert report["checks"]["Excel"]["status"] == "FAIL"
    assert report["checks"]["HTML"]["status"] == "FAIL"
    assert report["overall_status"] in ("PARTIAL", "FAIL")
    assert "Excel report missing or invalid" in report["errors"]


def test_no_prior_recommendations_is_skipped_not_failed(monkeypatch, tmp_path):
    """Day-one scenario: no prior recommendations means Trade
    Performance/Excel/HTML never run at all -- that must not read as a
    FAIL, matching trade_performance.py's own NO_PRIOR_RECOMMENDATIONS
    status semantics (see run_daily_performance_evaluation())."""
    _isolate(monkeypatch, tmp_path)
    (tmp_path / "daily_run_latest.json").write_text(json.dumps({"a": 1}))
    (tmp_path / "screening_latest.json").write_text(json.dumps({"b": 2}))
    (tmp_path / "system_health.json").write_text(json.dumps({"d": 4}))

    report = vr.generate_validation_report(
        run_status="SUCCESS",
        elapsed_seconds=3.0,
        steps={"Screening Completed": True},
        update_summary={"processed": 50, "succeeded": 50, "failed": 0},
        perf_report={"status": "NO_PRIOR_RECOMMENDATIONS"},
        notify_result={"attempted": {"telegram": False}, "sent_via": None},
        health_ok=True,
    )

    assert report["checks"]["Trade Performance"]["status"] == "SKIPPED"
    assert report["checks"]["Excel"]["status"] == "SKIPPED"
    assert report["checks"]["HTML"]["status"] == "SKIPPED"
    assert report["checks"]["Telegram"]["status"] == "SKIPPED"
    # None of the above are real failures, so the run can still read PASS
    # even though trade_performance_latest.json/history.csv weren't written.
    assert report["overall_status"] == "PASS"


def test_health_monitor_failure_is_a_real_fail(monkeypatch, tmp_path):
    _isolate(monkeypatch, tmp_path)
    _write_all_expected_files(tmp_path)

    report = vr.generate_validation_report(
        run_status="PARTIAL",
        elapsed_seconds=10.0,
        steps={"Screening Completed": True},
        update_summary={"processed": 50, "succeeded": 50, "failed": 0},
        perf_report={
            "status": "OK",
            "excel_report_path": str(tmp_path / "Performance_Report_2026_07_21.xlsx"),
            "html_dashboard_path": str(tmp_path / "performance_dashboard.html"),
        },
        notify_result={"attempted": {"telegram": True}, "sent_via": "telegram"},
        health_ok=False,  # the health monitor step itself raised
    )

    assert report["checks"]["Health Monitor"]["status"] == "FAIL"
    assert "Health Monitor update failed" in report["errors"]
    assert report["overall_status"] != "PASS"


def test_never_raises_even_with_missing_reports_dir(tmp_path, monkeypatch):
    """generate_validation_report() must be best-effort like every other
    step in daily_auto_run() -- a completely empty/nonexistent reports
    dir should degrade to a FAIL-heavy report, not raise."""
    empty_dir = tmp_path / "does_not_exist_yet"
    monkeypatch.setattr(vr, "REPORTS_DIR", empty_dir)
    monkeypatch.setattr(vr, "VALIDATION_REPORT_PATH", empty_dir / "validation_report.json")

    report = vr.generate_validation_report(
        run_status="FAILED",
        elapsed_seconds=1.0,
        steps={},
        update_summary={},
        perf_report=None,
        notify_result=None,
        health_ok=False,
    )
    # steps={} means "Market Data Updated" is unknown (None) rather than
    # explicitly False, so that one check reads SKIPPED rather than FAIL
    # -- every other check (Screening/Trade Performance/Excel/HTML/
    # Telegram/Health Monitor) has nothing to point to and correctly
    # reads FAIL. The function must not raise either way.
    assert report["overall_status"] in ("FAIL", "PARTIAL")
    assert report["checks"]["Screening"]["status"] == "FAIL"
    assert report["checks"]["Health Monitor"]["status"] == "FAIL"
    assert (empty_dir / "validation_report.json").exists()
