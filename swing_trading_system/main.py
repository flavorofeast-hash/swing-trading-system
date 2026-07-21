#!/usr/bin/env python3
import sys
from pathlib import Path
sys.path.insert(0, str(Path(__file__).parent))

import argparse
import json
import logging
import time as _time
from datetime import date, datetime

from src.utils.database_setup import setup_database
from src.data.data_ingestion import DataIngestion
from src.data.providers.angel_one import AngelOneProvider
from src.screeners.master_screener import MasterScreener
from src.backtest.engine import BacktestEngine
from src.notifications import notify_all
from src.health_monitor import record_run_outcome, generate_health_report
from src.trade_performance import run_daily_performance_evaluation
from src.validation_report import generate_validation_report
from src.utils.logger import get_logger

logger = get_logger("main")


class _WarningCollector(logging.Handler):
    """Collects WARNING+ log records emitted anywhere during a daily auto
    run, for the "Any warnings" field of the daily report (Phase 2).
    Attached to the root logger only for the duration of daily_auto_run().
    Every module's logger (src/utils/logger.py's get_logger()) propagates
    to root by default -- none of them set propagate=False -- so this
    sees every warning across the whole run without modifying any of
    those modules."""

    def __init__(self):
        super().__init__(level=logging.WARNING)
        self.messages = []
        self.setFormatter(logging.Formatter("%(levelname)s | %(name)s | %(message)s"))

    def emit(self, record):
        self.messages.append(self.format(record))

def print_banner():
    print("\n" + "="*60)
    print("       PROFESSIONAL SWING TRADING SYSTEM")
    print("       Institutional-Grade Framework")
    print("="*60 + "\n")

def init_system():
    print("Initializing system...")
    setup_database()
    print("System initialized!")

def update_data():
    print("Updating market data...")
    ingestion = DataIngestion()
    ingestion.run_full_update()

def run_screening():
    print("Running screening engine...")
    screener = MasterScreener()
    ingestion = DataIngestion()
    results = screener.screen_universe(ingestion.nifty_50_symbols)
    
    if not results:
        print("\nNo qualified setups found today.")
        return
    
    print("\n" + "="*80)
    print(f"   SCREENING RESULTS - {len(results)} QUALIFIED SETUPS")
    print("="*80)
    print(f"{'Symbol':<12} {'Score':>6} {'Entry':>12} {'Stop':>12} {'R:R':>6} {'Setup':>12}")
    print("-"*80)
    for r in results[:15]:
        print(f"{r['symbol']:<12} {r['master_score']:>6} Rs.{r['entry_price']:>9.2f} Rs.{r['stop_loss']:>9.2f} {r['risk_reward']:>6.2f} {r['setup_type']:>12}")
    print("="*80)

def run_backtest():
    print("Running backtest...")
    # BacktestEngine's constructor is (capital=, universe_symbols=,
    # data_feed=, entry_engine=) as of M4 -- this call previously used
    # a pre-M4 signature (strategy=, initial_capital=) that no longer
    # exists on the class, so this menu option crashed unconditionally.
    # Fixed to the current signature only; still a stub (see M4 design
    # doc for the full process_day()/finalize() driven run used in
    # M4.7-M4.9 -- wiring that up here is out of this fix's scope).
    BacktestEngine(capital=500000)
    print("Requires historical data")

def launch_dashboard():
    # Manual launch -- unchanged. The non-interactive data-refresh
    # behavior required for --auto lives in _refresh_dashboard_data()
    # below, which is a separate step used only by daily_auto_run().
    print("Launch dashboard: streamlit run src/dashboard/app.py")


# -----------------------------------------------------------------------
# Daily Auto Run -- orchestration only. Every step below calls existing,
# unmodified classes/functions (DataIngestion, MasterScreener,
# AngelOneProvider); nothing here re-implements screening, scoring,
# validation, or data-fetch logic. See main.py's git history for the
# full rationale of each design choice made here.
# -----------------------------------------------------------------------
def _persist_screening_results(results):
    """Write today's screening results, exactly as screen_universe()
    returns them (no reformatting, no new fields), to reports/ -- an
    existing directory that was already part of the project structure
    but previously unused. Not a new database table or model: a plain
    JSON snapshot only, so the daily run leaves a record even when
    nobody is watching the console."""
    reports_dir = Path(__file__).parent / "reports"
    reports_dir.mkdir(exist_ok=True)
    snapshot = {
        "date": date.today().isoformat(),
        "generated_at": datetime.now().isoformat(timespec="seconds"),
        "qualified_count": len(results),
        "results": results,
    }
    dated_path = reports_dir / f"screening_{date.today().isoformat()}.json"
    latest_path = reports_dir / "screening_latest.json"
    for path in (dated_path, latest_path):
        with open(path, "w") as f:
            json.dump(snapshot, f, indent=2, default=str)


def _persist_daily_report(report: dict) -> None:
    """Write the daily execution report (Phase 2) to reports/, mirroring
    _persist_screening_results()'s dated + "latest" pattern. Plain JSON
    snapshot only -- no new database table, no trading-logic involvement;
    every field in `report` is derived from data daily_auto_run() already
    computes for its console summary and log line."""
    reports_dir = Path(__file__).parent / "reports"
    reports_dir.mkdir(exist_ok=True)
    dated_path = reports_dir / f"daily_run_{date.today().strftime('%Y%m%d')}.json"
    latest_path = reports_dir / "daily_run_latest.json"
    for path in (dated_path, latest_path):
        with open(path, "w") as f:
            json.dump(report, f, indent=2, default=str)


def _refresh_dashboard_data() -> None:
    """Detect whether the dashboard's data needs refreshing and prepare
    it, without opening a browser or touching src/dashboard/app.py.

    src/dashboard/app.py currently renders entirely hardcoded/placeholder
    values (confirmed by reading it: no database query, no file read
    anywhere in it) -- there is no existing live data source for it to
    refresh yet. This step's job is therefore limited to what actually
    exists today: confirming reports/screening_latest.json (written by
    _persist_screening_results, immediately above) is present and dated
    today, since that is the one real, current artifact a future
    dashboard update could read. Raises if it's missing or stale, so a
    genuine problem still counts as a failed step rather than a silent
    no-op.
    """
    latest_path = Path(__file__).parent / "reports" / "screening_latest.json"
    if not latest_path.exists():
        raise RuntimeError("screening_latest.json not found -- screening must complete before dashboard refresh")
    with open(latest_path) as f:
        snapshot = json.load(f)
    if snapshot.get("date") != date.today().isoformat():
        raise RuntimeError("screening_latest.json is stale (not today's date)")


def _format_performance_notification(perf_report: dict) -> str:
    """Appends a Trade Performance Analytics block to the daily
    Telegram/email summary, in the exact layout the feature was
    specified with. Returns "" (no block at all) when there is nothing
    meaningful to report yet -- e.g. day one, before any prior-day
    recommendations exist -- rather than printing an all-zero block
    that would read as "the screener found nothing" instead of what it
    actually means ("nothing to evaluate yet")."""
    if not perf_report or perf_report.get("status") not in ("OK",):
        return ""
    stats = perf_report.get("statistics") or {}
    if not stats.get("recommendations"):
        return ""
    return (
        f"\n\nSwing Trading Performance\n"
        f"Yesterday Recommendations : {stats['recommendations']}\n"
        f"Triggered : {stats['triggered']}\n"
        f"Wins : {stats['wins']}\n"
        f"Losses : {stats['losses']}\n"
        f"No Trade : {stats['no_trades']}\n"
        f"Win Rate : {stats['win_rate_pct']}%\n"
        f"Average R : {stats['average_r']:+.2f}\n"
        f"Profit Factor : {stats['profit_factor']}"
    )


def daily_auto_run(live_provider=None, notifiers=None) -> int:
    """The full daily workflow, non-interactive, for `python main.py
    --auto` and Menu Option 6. Every step below is an existing call
    (AngelOneProvider.health_check(), DataIngestion.run_full_update(),
    MasterScreener.screen_universe()) -- this function only sequences
    them, handles per-step failure, and reports a summary + exit code.
    No prompts, no input() calls anywhere on this path, so it is safe
    to invoke from Windows Task Scheduler or cron with no one watching.

    live_provider: optional injected AngelOneProvider (or compatible
    stub), for testing without a real broker connection -- the same
    dependency-injection pattern DataIngestion.__init__ already uses,
    not a new abstraction.

    notifiers: optional injected list of notifications.NotificationProvider
    (or compatible stubs), passed straight through to notify_all() --
    lets tests exercise the notification step without ever calling a
    real Telegram/SMTP endpoint.

    Steps 2-4 of the spec (update market data / run validation / save
    to database) are one existing call, DataIngestion.run_full_update(),
    which already runs validate_symbol_ohlcv()/detect_bad_ohlc() before
    every save (see the data-validation fix). They cannot fail
    independently of each other in the current implementation, so they
    are attempted and reported together.
    """
    start = _time.perf_counter()
    steps = {}  # label -> True (ok) / False (failed) / None (skipped)
    qualified_count = 0
    symbols_updated = 0
    symbols_failed = 0
    update_summary = {"processed": 0, "succeeded": 0, "failed": 0, "skipped": 0, "failed_symbols": [], "skipped_symbols": []}
    results = []

    warning_collector = _WarningCollector()
    logging.getLogger().addHandler(warning_collector)

    try:
        print("\n========== DAILY AUTO RUN ==========\n")

        # Step 1: Authenticate
        provider = live_provider or AngelOneProvider()
        try:
            logged_in = bool(provider.health_check())
        except Exception as e:
            logged_in = False
            logger.error(f"Daily auto run: login step raised: {e}")
        steps["Login"] = logged_in
        print(f"{'✓' if logged_in else '✗'} Login")
        if not logged_in:
            logger.error("Daily auto run: Angel One authentication failed")

        # Steps 2-4: Update market data / validation / database
        # update_summary is a dict -- {"processed", "succeeded", "failed",
        # "skipped", "failed_symbols", "skipped_symbols"} -- from
        # DataIngestion.run_full_update() (Final Acceptance Audit Issue 2/3
        # fix). A per-symbol failure no longer raises out of this call at
        # all (each symbol is isolated inside update_all_stocks() now), so
        # this try/except only catches a genuinely structural failure
        # (e.g. the symbol list itself being unavailable).
        if steps["Login"]:
            try:
                ingestion = DataIngestion(live_provider=provider)
                update_summary = ingestion.run_full_update()
                symbols_updated = update_summary["succeeded"]
                symbols_failed = update_summary["failed"]
                steps["Market Data Updated"] = True
                steps["Validation Completed"] = True
                steps["Database Updated"] = True
                print("✓ Market Data Updated")
                print("✓ Validation Completed")
                print("✓ Database Updated")
                if symbols_failed:
                    print(f"  ({symbols_failed} of {update_summary['processed']} symbol(s) failed -- see warnings)")
                    logger.warning(f"Daily auto run: {symbols_failed} symbol(s) failed during market data update: {update_summary['failed_symbols']}")
            except Exception as e:
                update_summary = {"processed": 0, "succeeded": 0, "failed": 0, "skipped": 0, "failed_symbols": [], "skipped_symbols": []}
                symbols_updated = 0
                symbols_failed = 0
                steps["Market Data Updated"] = False
                steps["Validation Completed"] = False
                steps["Database Updated"] = False
                logger.error(f"Daily auto run: market data update failed: {e}")
                print("✗ Market Data Updated")
                print("✗ Validation Completed")
                print("✗ Database Updated")
        else:
            update_summary = {"processed": 0, "succeeded": 0, "failed": 0, "skipped": 0, "failed_symbols": [], "skipped_symbols": []}
            symbols_updated = 0
            symbols_failed = 0
            steps["Market Data Updated"] = None
            steps["Validation Completed"] = None
            steps["Database Updated"] = None
            logger.warning("Daily auto run: skipping market data update -- login failed")
            print("- Market Data Updated (skipped: login failed)")
            print("- Validation Completed (skipped: login failed)")
            print("- Database Updated (skipped: login failed)")

        # Step 5+6: Screening + persist results (continues even if the
        # market data update above failed or was skipped -- screening reads
        # whatever is already in daily_ohlcv, so it is safe to attempt on
        # existing historical data even without a fresh live pull today).
        try:
            screener = MasterScreener()
            universe_source = DataIngestion()
            results = screener.screen_universe(universe_source.nifty_50_symbols)
            _persist_screening_results(results)
            qualified_count = len(results)
            steps["Screening Completed"] = True
            print("✓ Screening Completed")
        except Exception as e:
            steps["Screening Completed"] = False
            logger.error(f"Daily auto run: screening failed: {e}")
            print("✗ Screening Completed")

        # Step 7: Dashboard data refresh (no browser, no app.py changes)
        try:
            _refresh_dashboard_data()
            steps["Dashboard Refreshed"] = True
            print("✓ Dashboard Refreshed")
        except Exception as e:
            steps["Dashboard Refreshed"] = False
            logger.error(f"Daily auto run: dashboard refresh failed: {e}")
            print("✗ Dashboard Refreshed")

        # Step 7.5 (Trade Performance Analytics): evaluate YESTERDAY's
        # MasterScreener recommendations against TODAY's OHLC (the
        # market data update in Steps 2-4 above has, if it succeeded,
        # already written today's candles to daily_ohlcv by this point).
        # Deliberately not gated on Steps 2-6 succeeding: this reads
        # whatever is already in daily_ohlcv/reports/, the same
        # "attempt on existing data even without a fresh pull today"
        # posture Step 5+6 (Screening) already takes above. A missing
        # prior-day recommendations file (e.g. day one of this feature,
        # or a day the scheduler didn't run) is NOT a failure -- see
        # trade_performance.run_daily_performance_evaluation()'s
        # "NO_PRIOR_RECOMMENDATIONS" status, which is intentionally not
        # counted as a failed step below.
        perf_report = None
        try:
            perf_report = run_daily_performance_evaluation()
            if perf_report.get("status") == "ERROR":
                steps["Trade Performance Evaluated"] = False
                print("✗ Trade Performance Evaluated")
            else:
                steps["Trade Performance Evaluated"] = True
                stats = perf_report.get("statistics") or {}
                print(f"✓ Trade Performance Evaluated ({perf_report.get('status')}, "
                      f"{stats.get('recommendations', 0)} recs from {perf_report.get('rec_date') or 'n/a'})")
        except Exception as e:
            steps["Trade Performance Evaluated"] = False
            logger.error(f"Daily auto run: trade performance evaluation failed: {e}")
            print("✗ Trade Performance Evaluated")

        # Step 8: Execution summary
        elapsed = _time.perf_counter() - start
        minutes, seconds = divmod(int(elapsed), 60)
        failed = [k for k, v in steps.items() if v is False]
        skipped = [k for k, v in steps.items() if v is None]
        # Final Acceptance Audit Issue 2/3: a per-symbol market-data
        # failure no longer raises (it's isolated inside
        # update_all_stocks()), so `steps["Market Data Updated"]` alone
        # can no longer signal "some symbols didn't actually update
        # today." symbols_failed (from update_summary) is checked here
        # explicitly so that outcome still downgrades status instead of
        # silently reporting SUCCESS.
        if not failed and not skipped and not symbols_failed:
            status = "SUCCESS"
        elif steps.get("Screening Completed"):
            status = "PARTIAL"
        else:
            status = "FAILED"

        print(f"\nQualified Setups: {qualified_count}")
        print(f"\nExecution Time:\n{minutes:02d}:{seconds:02d}")
        print(f"\nStatus:\n{status}")
        print("\n=====================================\n")

        logger.info(
            f"Daily auto run finished: status={status} qualified={qualified_count} "
            f"elapsed={minutes:02d}:{seconds:02d} failed={failed} skipped={skipped}"
        )
    finally:
        # Detach the collector regardless of outcome above -- a leaked
        # handler on the root logger would double-collect (or leak
        # memory) across repeated in-process calls, e.g. in tests that
        # invoke daily_auto_run() more than once.
        logging.getLogger().removeHandler(warning_collector)

    # Step 9 (Phase 2): build + persist the daily execution report.
    # Best-effort like everything past screening -- a report-write
    # failure is logged, not raised, and does not change `status` or
    # the return code below.
    try:
        report = {
            "run_date": date.today().isoformat(),
            "run_datetime": datetime.now().isoformat(timespec="seconds"),
            "execution_duration": f"{minutes:02d}:{seconds:02d}",
            "execution_duration_seconds": round(elapsed, 1),
            "market_update_status": steps.get("Market Data Updated"),
            "symbols_updated": symbols_updated,
            "symbols_processed": update_summary["processed"],
            "symbols_succeeded": update_summary["succeeded"],
            "symbols_failed": update_summary["failed"],
            "symbols_skipped": update_summary["skipped"],
            "failed_symbols": update_summary["failed_symbols"],
            "screening_completed": bool(steps.get("Screening Completed")),
            "qualified_setups": qualified_count,
            "top_setups": [
                {"symbol": r["symbol"], "master_score": r["master_score"], "setup_type": r["setup_type"]}
                for r in results[:5]
            ],
            "warnings": warning_collector.messages,
            "exit_status": status,
            "trade_performance": perf_report,
        }
        _persist_daily_report(report)
        print("✓ Daily Report Written")
    except Exception as e:
        logger.error(f"Daily auto run: report persistence failed: {e}")
        print("✗ Daily Report Written")

    # Step 10 (Phase 3): send a run summary through the notification
    # layer, best-effort. Per spec, notification failure -- including no
    # provider being configured at all -- must never fail the run itself,
    # so this is deliberately outside the failed/skipped/status logic
    # above and wrapped in its own try/except.
    notify_result = None
    try:
        notify_message = (
            f"Swing Trading System - Daily Auto Run\n"
            f"Status: {status}\n"
            f"Qualified Setups: {qualified_count}\n"
            f"Symbols Updated: {symbols_updated} (processed {update_summary['processed']}, "
            f"failed {update_summary['failed']}, skipped {update_summary['skipped']})\n"
            f"Execution Time: {minutes:02d}:{seconds:02d}\n"
            f"Warnings: {len(warning_collector.messages)}\n"
            f"Failed steps: {', '.join(failed) if failed else 'none'}\n"
            f"Skipped steps: {', '.join(skipped) if skipped else 'none'}"
            f"{_format_performance_notification(perf_report)}"
        )
        notify_result = notify_all(notify_message, providers=notifiers)
        if notify_result["sent_via"]:
            logger.info(f"Daily auto run: notification sent via {notify_result['sent_via']}")
            print(f"✓ Notification Sent ({notify_result['sent_via']})")
        else:
            logger.info("Daily auto run: no notification provider succeeded or was configured")
            print("- Notification Sent (skipped: no provider configured)")
    except Exception as e:
        logger.error(f"Daily auto run: notification step raised unexpectedly: {e}")
        print("- Notification Sent (error, run continues)")

    # Step 11 (Phase 4): record this run's outcome and refresh the health
    # snapshot (reports/system_health.json). Best-effort, like the report
    # and notification steps above -- a health-monitoring failure must
    # not fail the daily run itself.
    health_ok = False
    try:
        record_run_outcome(status, steps.get("Login", False))
        generate_health_report()
        health_ok = True
        print("✓ Health Report Updated")
    except Exception as e:
        logger.error(f"Daily auto run: health monitoring step failed: {e}")
        print("✗ Health Report Updated")

    # Step 12 (v2.0.0 Final Release Finalization): self-validation --
    # cross-checks that everything the steps above claim to have
    # produced actually exists on disk and looks sane, and writes that
    # summary to reports/validation_report.json. Deliberately the very
    # last step and best-effort like the three before it: a bug in the
    # validation report itself must never fail (or even affect the exit
    # code of) the daily run it is reporting on.
    try:
        generate_validation_report(
            run_date=date.today(),
            run_status=status,
            elapsed_seconds=elapsed,
            steps=steps,
            update_summary=update_summary,
            perf_report=perf_report,
            notify_result=notify_result,
            health_ok=health_ok,
            warnings=warning_collector.messages,
        )
        print("✓ Self Validation Report Written")
    except Exception as e:
        logger.error(f"Daily auto run: self-validation report failed: {e}")
        print("✗ Self Validation Report Written")

    # Step 13: Return code -- 0 only if every step actually ran and
    # succeeded; any failed or skipped step returns 1, so a scheduler
    # (or a person checking Task Scheduler's last result) can tell a
    # run needs attention without parsing the log.
    return 0 if status == "SUCCESS" else 1


def show_menu():
    print_banner()
    while True:
        print("\nMAIN MENU")
        print("-"*40)
        print("1. Initialize System")
        print("2. Update Market Data")
        print("3. Run Screening Engine")
        print("4. Run Backtest")
        print("5. Launch Dashboard")
        print("6. Daily Auto Run")
        print("0. Exit")
        print("-"*40)
        choice = input("Select option: ").strip()
        if choice == "1":
            init_system()
        elif choice == "2":
            update_data()
        elif choice == "3":
            run_screening()
        elif choice == "4":
            run_backtest()
        elif choice == "5":
            launch_dashboard()
        elif choice == "6":
            daily_auto_run()
        elif choice == "0":
            print("Goodbye!")
            break
        else:
            print("Invalid option")

def main():
    parser = argparse.ArgumentParser()
    parser.add_argument("--init", action="store_true")
    parser.add_argument("--update-data", action="store_true")
    parser.add_argument("--screen", action="store_true")
    parser.add_argument("--backtest", action="store_true")
    parser.add_argument("--dashboard", action="store_true")
    parser.add_argument("--menu", action="store_true")
    parser.add_argument("--auto", action="store_true",
                         help="Run the full daily workflow non-interactively and exit "
                              "(for Windows Task Scheduler / cron; no prompts, no GUI).")
    args = parser.parse_args()

    if args.auto:
        sys.exit(daily_auto_run())

    if not any(vars(args).values()):
        args.menu = True
    if args.init:
        init_system()
    if args.update_data:
        update_data()
    if args.screen:
        run_screening()
    if args.backtest:
        run_backtest()
    if args.dashboard:
        launch_dashboard()
    if args.menu:
        show_menu()

if __name__ == "__main__":
    main()
