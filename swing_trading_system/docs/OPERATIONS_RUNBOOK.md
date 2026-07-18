# Swing Trading System — Operations Runbook

Scope: operating `python main.py --auto` (Menu Option 6: Daily Auto Run) unattended, on Windows Task Scheduler, for 30 days of unattended paper trading. This runbook does not change and is not a substitute for `M5_Production_Operations_Manual.docx` (the earlier operational readiness review); it documents the automation layer added on top of it (daily execution report, notification layer, health monitoring, live dashboard watchlist).

No trading strategy, indicator, risk-management, database-schema, screening, or position-sizing logic is described or changed here — this document is entirely about running the existing, unchanged workflow reliably without a person watching it.

---

## 1. Daily Workflow

Every day, `daily_auto_run()` (`main.py`) runs the same sequence, whether started from `python main.py --auto`, Menu Option 6, or Windows Task Scheduler:

1. **Login** — `AngelOneProvider.health_check()`.
2. **Market Data Update / Validation / Database Update** — one call, `DataIngestion.run_full_update()`. Every candle is validated (`validate_symbol_ohlcv`, `detect_bad_ohlc`) before being saved; invalid candles are dropped and logged as `DataQualityIssue` records, not written to `daily_ohlcv`.
3. **Screening** — `MasterScreener.screen_universe()` against the existing NIFTY-50 symbol list. Runs even if step 2 failed or was skipped (it reads whatever is already in `daily_ohlcv`), so a login failure does not silently produce an empty day.
4. **Dashboard data refresh** — confirms `reports/screening_latest.json` is present and dated today. No browser is opened.
5. **Execution summary** — printed to console and written to `logs/trading_system.log` via `logger.info(...)`.
6. **Daily report** — `reports/daily_run_latest.json` and `reports/daily_run_YYYYMMDD.json` (run date/time, duration, market update status, symbols updated, screening status, qualified-setup count, top 5 setups, any WARNING+/ERROR log lines from the run, exit status).
7. **Notification** — a summary is sent via `src/notifications.py`'s `notify_all()`: Telegram first, then email, then WhatsApp (not yet implemented — see §6). If no channel is configured, this is logged and skipped; it never fails the run.
8. **Health snapshot** — `reports/system_health.json` is refreshed (last successful/failed run, consecutive failures, last successful login, `daily_ohlcv` row count, latest screening summary, disk-space and log-size warnings). One line is appended to `reports/run_history.jsonl` per run — this is the only new persistent state this automation layer adds; it is never rewritten, only appended to.

**Exit code**: `0` only if every step ran and succeeded (`status = SUCCESS`). Any failed or skipped step returns `1` (`PARTIAL` if screening still completed on old data, `FAILED` otherwise). Task Scheduler's "Last Run Result" reflects this directly.

**Dashboard**: `src/dashboard/app.py`'s Watchlist panel now reads live data from `reports/screening_latest.json` (Phase 5). Every other panel (Market Health, Portfolio, Performance charts) is still hardcoded/placeholder — that has not changed and is out of scope for this runbook.

---

## 2. Windows Task Scheduler Setup

| Setting | Value |
|---|---|
| **Trigger** | Daily, Monday–Friday, at the recommended time below. Windows Task Scheduler has no NSE-holiday calendar; the script itself does not skip exchange holidays either (see §9 — Common Failures). A holiday run completes normally but with no new data, which is expected and harmless, not an error. |
| **Recommended execution time** | **16:00 IST**, after NSE's 15:30 close. This leaves a buffer for Angel One's end-of-day candle data to settle before the pull; running immediately at 15:30 risks pulling an incomplete final candle. |
| **Action → Program/script** | Full path to the Python interpreter used for this project (see below — do not assume `python` is on PATH under the Task Scheduler service account). |
| **Action → Add arguments** | `main.py --auto` |
| **Action → Start in (working directory)** | The project root containing `main.py` (the same folder as `config/`, `src/`, `reports/`, `logs/`) — **this must be set**, or relative paths inside the script (`reports/`, `logs/`, `database/`) will resolve against Task Scheduler's default working directory instead of the project. |
| **Run whether user is logged on or not** | Yes, with "Do not store password" unchecked and valid credentials — required for a task to run unattended when no one is logged in. |
| **Logging** | `daily_auto_run()` already writes every step to `logs/trading_system.log` (rotating, 10 MB × 5 backups — see `LOGGING_CONFIG` in `config/settings.py`) regardless of how it was launched. No separate Task Scheduler logging is required for the run's own log; Task Scheduler's own History tab (see §8) is sufficient for scheduling-level auditing (did the task fire, what was its exit code). |
| **Retry policy** | In the task's Settings tab: "If the task fails, restart every **15 minutes**, up to **2** times." `daily_auto_run()` is idempotent (verified — see the 8-part production-readiness verification: two consecutive runs produce no duplicate `daily_ohlcv` rows and consistent screening output), so an automatic retry after a transient failure (e.g. a brief network blip) is safe. A retry does send an additional Telegram/email notification for that attempt — a minor, expected side effect, not a bug. |
| **Failure policy** | No email/alerting is configured inside Task Scheduler itself — the notification step (§1, step 7) already sends a message on every run, including failed ones, so that is the effective alerting channel. Additionally, check `reports/system_health.json`'s `consecutive_failures` field (see §7) as a standing indicator that does not depend on any single day's Telegram message having been seen. |
| **Stop the task if it runs longer than** | 2 hours (safety net only — a normal run against 50 symbols takes well under a minute based on production testing; 2 hours indicates something is genuinely hung, e.g. a network call without its own timeout). |

**Finding the Python executable path**: from the environment you intend to run the scheduled task under, run:

```
python -c "import sys; print(sys.executable)"
```

Use that exact path (typically something like `C:\Users\<you>\AppData\Local\Programs\Python\Python31x\python.exe`, or the `Scripts\python.exe` inside a virtual environment if one is used for this project) as the "Program/script" value — not the bare word `python`, since the Task Scheduler service context often does not have the same PATH as an interactive shell.

**Suggested Action string, concretely**:
- Program/script: `C:\path\to\python.exe`
- Add arguments: `main.py --auto`
- Start in: `C:\swing_trading_system\swing_trading_system` (adjust to wherever this repository actually lives on the machine running the task)

---

## 3. Weekly Maintenance

- Review `reports/system_health.json`: `consecutive_failures` should be 0; `disk_space.warning` and `log_size.warning` should both be `false`.
- Skim the past week's `reports/daily_run_YYYYMMDD.json` files for a `warnings` list that is non-empty on multiple days — a recurring warning (e.g. the same symbol repeatedly rejected by `detect_bad_ohlc`) is worth investigating even if the run still reported `SUCCESS`.
- Confirm `logs/trading_system.log` is rotating (should never exceed ~50 MB given the 10 MB × 5 backups config) and that no unexpected `logs/<date>/app.log` growth is happening from the SmartApi SDK's own logger (see M5 manual, R2).
- Spot-check that the dashboard's Watchlist tab (Phase 5) still shows a live `generated_at` timestamp matching a recent run, not a stale one.

## 4. Monthly Maintenance

- Full database integrity pass: row counts, duplicate-key check, index presence — the same checks used in the HIGH-fixes-turn's Task 4 and the 8-part verification's Part 1 (`PRAGMA index_list` / `PRAGMA index_info`, not a text search of `sqlite_master.sql`, since inline `UniqueConstraint`s have `sql=NULL`).
- Review `archive/` for paper-trading demo data that should be rotated out once a real 30-day campaign has real data to compare against.
- Confirm `requirements.txt` versions still install cleanly in a fresh environment (`pip install -r requirements.txt`) before any dependency has drifted far enough to require investigation.
- Re-run the full test suite (`python -m pytest -q`) to catch any environment drift; expect 330 passed, 1 xfailed (as of this runbook).

## 5. Backup Procedure

- **Database**: `database/trading_system.db` is a single SQLite file — copy it (with the trading system stopped, or via SQLite's own `.backup` command to avoid reading a mid-write file) to a separate location before any manual schema or data change. This project's established pattern for a risky in-place change is to keep the pre-change table under a `_backup` suffix rather than deleting it (see `scripts/fix_daily_ohlcv_primary_key.py`'s `daily_ohlcv_pre_id_fix_backup`).
- **Reports**: `reports/*.json` and `reports/run_history.jsonl` are small, append-friendly, and safe to copy directly; they are not database state.
- **Configuration**: `.env` (never commit this — it holds live credentials) and `config/settings.py` (safe to commit; contains no secrets, only `os.getenv(...)` references).
- **Paper trading state**: `paper_trading_state/` — copy before any reset, exactly as was done for the M4.9 demo data (see `archive/paper_trading_demo_m4.9_.../README.txt` for the precedent).

## 6. Recovery Procedure

- **Corrupted or lost database**: restore the most recent `database/trading_system.db` backup, then run `python -m pytest tests/ -k database` (or the full suite) to confirm the restored file matches the schema every model expects.
- **A bad daily run**: because `daily_auto_run()` is idempotent, simply re-running `python main.py --auto` (or Menu Option 6) after fixing the underlying cause is safe — it will not create duplicate `daily_ohlcv` rows or duplicate qualified-setup entries; `reports/*_latest.json` are always overwritten with the new run's data, not appended to.
- **Notification channel down**: this by design never blocks or fails the run (§1, step 7); no recovery action is required beyond fixing the channel itself when convenient. `WhatsAppNotifier` is currently a placeholder (`src/notifications.py`) — it always returns "not configured" and is not a real channel yet, so its absence is expected, not a fault.
- **Health report shows rising `consecutive_failures`**: check `logs/trading_system.log` for the specific step that failed (Login is the most likely first point of failure — see §9), fix the root cause, and confirm the next run's health snapshot resets the counter to 0.

## 7. Credential Rotation

Claude/this automation cannot perform credential rotation — it requires the Angel One developer portal (with 2FA) and Telegram's @BotFather, both of which need a human in the loop. This section only documents *what* to rotate and *where it's read from*, not how to perform the rotation itself.

- `ANGEL_ONE_API_KEY`, `ANGEL_ONE_CLIENT_ID`, `ANGEL_ONE_PASSWORD`, `ANGEL_ONE_TOTP` — read from `.env` via `API_KEYS` in `config/settings.py`.
- `TELEGRAM_BOT_TOKEN`, `TELEGRAM_CHAT_ID` — read from `.env` via `TELEGRAM_CONFIG`.
- `SMTP_HOST`, `SMTP_USER`, `SMTP_PASSWORD`, `EMAIL_FROM`, `EMAIL_TO` — read from `.env` via `EMAIL_CONFIG` (new in Phase 3; optional — absent by default, see `.env.example`).

After rotating any of the above in `.env`, restart any running dashboard/process and run one manual `python main.py --auto` to confirm `validate_credentials()` reports no problems before trusting the next scheduled run.

**Standing reminder from the earlier security audit**: the three specific credential values already known to have been exposed (an Angel One API key, a TOTP secret, and a Telegram bot token — not reproduced here) must be rotated by the user directly in the Angel One developer portal and via @BotFather; this has been flagged since the M5/M6 audits and is unchanged by this automation work.

## 8. Scheduler Verification

After creating the Task Scheduler task (§2):

1. Right-click the task → **Run** once manually, outside its normal trigger time, and confirm: exit code in the task's **Last Run Result** column is `0x0` (maps to the script's `sys.exit(0)`), `reports/daily_run_latest.json` and `reports/system_health.json` both have a fresh `generated_at`/`run_datetime`, and a notification arrived on whichever channel is configured.
2. Check the **History** tab for that task (enable "Enable All Tasks History" under Task Scheduler's Actions menu if History is empty) — confirms the task actually fired at its trigger time versus, e.g., being blocked by "run only if on AC power" or "run only if network available" conditions worth double-checking under the task's Conditions tab.
3. Deliberately trigger a failure once (e.g., temporarily rename `.env` so login fails) and confirm: exit code is `0x1`, the notification still arrives (reporting `PARTIAL` or `FAILED`), and `reports/system_health.json`'s `consecutive_failures` increments. Restore `.env` afterward and re-run to confirm the counter resets to 0.
4. Confirm the task is set to run under an account that stays valid unattended (a service account or a user account with "Run whether user is logged on or not", not a session that will be logged out).

## 9. Common Failures

| Symptom | Likely cause | Where to look |
|---|---|---|
| `✗ Login`, everything after shows "(skipped: login failed)" | Expired/incorrect Angel One credentials, TOTP drift, or the exposed-credential rotation (§7) not yet done | `logs/trading_system.log` for the specific exception; `.env`'s `ANGEL_ONE_*` values |
| `status: PARTIAL` every day even though login succeeds | `DataIngestion.run_full_update()` step raising partway through (e.g. a single symbol's API call failing) | `reports/daily_run_YYYYMMDD.json`'s `warnings` list; `logs/trading_system.log` |
| Task Scheduler shows "Last Run Result: (0x1)" with no console output visible | Expected — `--auto` mode produces no interactive window; check `logs/trading_system.log` and `reports/daily_run_latest.json` instead of expecting a visible console | N/A |
| No notification arrives despite `status: SUCCESS` | No channel configured (`validate_credentials()` returns problems for both Telegram and email) — this is a silent-by-design skip, not a bug | `reports/daily_run_latest.json`'s absence of a "sent_via" isn't tracked there; check `logs/trading_system.log` for `"no provider succeeded or was configured"` |
| Dashboard Watchlist shows "No live screening data yet" | `reports/screening_latest.json` missing or was never generated — run Menu Option 3 or Daily Auto Run at least once | `reports/` directory listing |
| Run executes on a market holiday and reports `SUCCESS` with 0 new setups or stale-looking data | Expected — the scheduler and script have no NSE holiday calendar (§2); this is not a fault | N/A — consider it informational |
| `reports/system_health.json`'s `consecutive_failures` climbing | Something failing at the same step every day | `reports/run_history.jsonl` (append-only, one line per run) cross-referenced with `logs/trading_system.log` timestamps |

## 10. Troubleshooting Guide

1. **Start with `reports/daily_run_latest.json`** — it has the summarized status, symbols updated, qualified count, and any warnings for the most recent run, without needing to parse the full log.
2. **Then `reports/system_health.json`** — tells you whether this is a one-off or a pattern (`consecutive_failures`), and whether disk/log growth might be a contributing factor.
3. **Then `logs/trading_system.log`** — full detail, in order, for the specific run; search for `ERROR` first, then the surrounding `INFO` lines for context.
4. **Reproduce manually**: `python main.py --auto` from an interactive shell in the project's working directory reproduces exactly what the scheduled task does, with console output visible — the fastest way to see a failure live rather than after the fact.
5. **Isolate a step**: the individual menu options (`--update-data`, `--screen`, `--dashboard`) exercise the same underlying code as the corresponding step inside `--auto`, and are useful for narrowing down which step is actually failing without waiting through the full sequence.
6. **When in doubt about data integrity**, don't guess — query `daily_ohlcv` directly (`PRAGMA index_list`, row counts, `source` column breakdown) rather than assuming from the console summary; the earlier audits in this project's history repeatedly found that the honest, primary-source answer came from the database, not from a log line.

---

*This runbook covers the automation layer only (Phases 1–6 of the unattended-operation build). For the underlying application's full operational readiness review — deployment, config, monitoring, error recovery, security, and secret management in depth — see `M5_Production_Operations_Manual.docx`.*
