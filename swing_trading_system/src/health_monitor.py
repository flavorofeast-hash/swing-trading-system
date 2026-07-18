"""Health monitoring for unattended daily operation (Phase 4). Produces a
single-file snapshot, reports/system_health.json, describing whether the
automated daily run is healthy: when it last succeeded/failed, how many
times it has failed in a row, whether the broker login is working,
whether the database and screening pipeline look current, and whether
disk or log growth needs attention.

Read-only with one exception: daily_auto_run() (main.py) appends one line
to reports/run_history.jsonl at the end of every run, via
record_run_outcome() below, purely so this module has something to derive
"last successful run" / "consecutive failures" from without adding a new
database table or touching daily_ohlcv. Everything else here only reads
existing files and does one read-only COUNT(*) query against daily_ohlcv.
"""
import json
import shutil
import sys
from datetime import datetime
from pathlib import Path

sys.path.insert(0, str(Path(__file__).parent.parent))

from config.settings import BASE_DIR, LOGS_DIR, REPORTS_DIR
from src.utils.logger import get_logger

logger = get_logger("health_monitor")

RUN_HISTORY_PATH = REPORTS_DIR / "run_history.jsonl"
HEALTH_REPORT_PATH = REPORTS_DIR / "system_health.json"

# Generic operational thresholds -- not trading parameters, so out of
# scope of the "do not change strategy/scoring/position sizing" constraint.
DISK_FREE_WARNING_BYTES = 2 * 1024 ** 3       # warn below 2 GB free
DISK_FREE_WARNING_PERCENT = 10.0              # or below 10% free
LOG_SIZE_WARNING_BYTES = 500 * 1024 ** 2      # warn above 500 MB of logs


def record_run_outcome(status: str, login_success: bool) -> None:
    """Append one compact line to reports/run_history.jsonl describing
    this run's outcome. Called by daily_auto_run() at the very end of
    every run (success or failure alike). Append-only, never rewritten,
    so a crash mid-write can only ever lose the last line, not corrupt
    prior history."""
    REPORTS_DIR.mkdir(exist_ok=True)
    entry = {
        "run_datetime": datetime.now().isoformat(timespec="seconds"),
        "status": status,
        "login_success": bool(login_success),
    }
    try:
        with open(RUN_HISTORY_PATH, "a") as f:
            f.write(json.dumps(entry, default=str) + "\n")
    except Exception as e:
        logger.error(f"health_monitor: failed to append run history: {e}")


def _read_run_history() -> list:
    if not RUN_HISTORY_PATH.exists():
        return []
    entries = []
    with open(RUN_HISTORY_PATH) as f:
        for line in f:
            line = line.strip()
            if not line:
                continue
            try:
                entries.append(json.loads(line))
            except json.JSONDecodeError:
                continue  # tolerate a partially-written last line
    return entries


def _database_row_count() -> int:
    """Read-only COUNT(*) against daily_ohlcv -- same table
    MasterScreener.load_stock_data() already reads from, no schema
    involvement."""
    from src.utils.database_models import get_session, DailyOHLCV
    session = get_session()
    try:
        return session.query(DailyOHLCV).count()
    except Exception as e:
        logger.error(f"health_monitor: database row count query failed: {e}")
        return -1
    finally:
        session.close()


def _latest_screening_summary() -> dict:
    path = REPORTS_DIR / "screening_latest.json"
    if not path.exists():
        return {"available": False}
    try:
        with open(path) as f:
            snapshot = json.load(f)
        return {
            "available": True,
            "date": snapshot.get("date"),
            "generated_at": snapshot.get("generated_at"),
            "qualified_count": snapshot.get("qualified_count"),
        }
    except Exception as e:
        logger.error(f"health_monitor: could not read screening_latest.json: {e}")
        return {"available": False, "error": str(e)}


def _disk_space_status() -> dict:
    usage = shutil.disk_usage(str(BASE_DIR))
    free_percent = (usage.free / usage.total) * 100 if usage.total else 0.0
    warning = usage.free < DISK_FREE_WARNING_BYTES or free_percent < DISK_FREE_WARNING_PERCENT
    return {
        "free_bytes": usage.free,
        "total_bytes": usage.total,
        "free_percent": round(free_percent, 1),
        "warning": warning,
    }


def _log_size_status() -> dict:
    total_bytes = 0
    if LOGS_DIR.exists():
        for path in LOGS_DIR.rglob("*"):
            if path.is_file():
                try:
                    total_bytes += path.stat().st_size
                except OSError:
                    pass
    return {
        "total_bytes": total_bytes,
        "warning": total_bytes > LOG_SIZE_WARNING_BYTES,
    }


def generate_health_report() -> dict:
    """Build the full health snapshot and write it to
    reports/system_health.json. Every field is derived from either
    run_history.jsonl (this module's own append-only log) or existing
    reports/database state -- nothing here re-runs or duplicates the
    daily workflow itself."""
    history = _read_run_history()

    last_successful_run = None
    last_failed_run = None
    last_successful_login = None
    consecutive_failures = 0

    for entry in reversed(history):
        if entry.get("status") == "SUCCESS" and last_successful_run is None:
            last_successful_run = entry["run_datetime"]
        if entry.get("status") != "SUCCESS" and last_failed_run is None:
            last_failed_run = entry["run_datetime"]
        if entry.get("login_success") and last_successful_login is None:
            last_successful_login = entry["run_datetime"]

    for entry in reversed(history):
        if entry.get("status") != "SUCCESS":
            consecutive_failures += 1
        else:
            break

    report = {
        "generated_at": datetime.now().isoformat(timespec="seconds"),
        "last_successful_run": last_successful_run,
        "last_failed_run": last_failed_run,
        "consecutive_failures": consecutive_failures,
        "last_successful_angel_one_login": last_successful_login,
        "database_row_count": _database_row_count(),
        "latest_screening_report": _latest_screening_summary(),
        "disk_space": _disk_space_status(),
        "log_size": _log_size_status(),
        "runs_recorded": len(history),
    }

    REPORTS_DIR.mkdir(exist_ok=True)
    try:
        with open(HEALTH_REPORT_PATH, "w") as f:
            json.dump(report, f, indent=2, default=str)
    except Exception as e:
        logger.error(f"health_monitor: failed to write system_health.json: {e}")

    return report


def main():
    report = generate_health_report()
    print(json.dumps(report, indent=2, default=str))


if __name__ == "__main__":
    main()
