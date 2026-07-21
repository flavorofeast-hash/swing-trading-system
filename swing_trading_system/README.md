# Swing Trading System — v2.0.0

An institutional-style, NIFTY-50 swing trading research and automation platform: market data ingestion, technical screening and scoring, entry/exit rule generation, backtesting, paper trading, daily unattended automation, and — as of v2.0.0 — full Trade Performance Analytics with Excel/HTML reporting and a self-validation layer.

This README is the entry point. For deep operational detail (scheduler internals, credential rotation, failure-mode tables), see [`docs/OPERATIONS_RUNBOOK.md`](docs/OPERATIONS_RUNBOOK.md) — this file summarizes and links to it rather than duplicating it, so the two documents can't drift out of sync.

---

## 1. Installation

**Requirements**: Python 3.10+ (developed and tested on 3.10), pip, and (for live data) an Angel One trading account with API access.

```bash
# 1. Get the code (copy/clone the project folder), then from the project root:
cd swing_trading_system

# 2. Create and activate a virtual environment (recommended, not required)
python -m venv venv
venv\Scripts\activate        # Windows
source venv/bin/activate     # macOS/Linux

# 3. Install dependencies
pip install -r requirements.txt

# 4. Configure credentials
copy .env.example .env       # Windows
cp .env.example .env         # macOS/Linux
# then edit .env with your real Angel One / Telegram / email values

# 5. Initialize the database
python main.py --init
# (equivalent to Menu Option 1, or calling src.utils.database_setup.setup_database() directly)
```

At this point `python main.py` (no flags) opens the interactive menu; `python main.py --auto` runs the full unattended daily workflow once, the same way a scheduled task would.

## 2. Dependencies

From `requirements.txt`:

| Package | Used for |
|---|---|
| `pandas`, `numpy`, `scipy` | OHLCV data handling, indicators, statistics (backtesting, robustness studies) |
| `SQLAlchemy` | ORM / database layer (`src/utils/database_models.py`) over the SQLite file at `database/trading_system.db` |
| `yfinance` | Fallback/alternate market data provider (`src/data/providers/yahoo_finance.py`) |
| `smartapi-python`, `pyotp` | Angel One broker connectivity and TOTP-based login (`src/data/angel_one_client.py`) |
| `streamlit` | The live dashboard app (`src/dashboard/app.py`) |
| `plotly` | Charts in both the Streamlit dashboard and the standalone `performance_dashboard.html` |
| `openpyxl` | The 7-sheet `Performance_Report_*.xlsx` generator (`src/performance_excel.py`) — added in the Trade Performance Analytics feature, not previously a dependency |
| `apscheduler` | Available for in-process scheduling; production scheduling is done via Windows Task Scheduler (§5 below), not this library, per `docs/OPERATIONS_RUNBOOK.md` |
| `requests`, `python-dotenv` | HTTP calls (Telegram, broker API) and `.env` loading |
| `pytest` | The test suite (`tests/`) |

## 3. Folder Structure

```
swing_trading_system/
├── main.py                    # Entry point -- interactive menu and --auto (unattended) mode
├── auto_alert.py               # Telegram send_telegram() primitive, reused by src/notifications.py
├── requirements.txt
├── .env / .env.example         # Credentials (never commit .env)
├── config/
│   └── settings.py             # ALL tunable thresholds, paths, and config dicts live here --
│                                # scoring/entry/exit rules are never hard-coded in business logic
├── src/
│   ├── data/                   # Ingestion, providers (Angel One / Yahoo), validation
│   ├── screeners/               # MasterScreener -- technical scoring, entry/stop/target calc
│   ├── selection/, entry_v2/   # V1/V2 entry engine implementations (see ENTRY_ENGINE flag)
│   ├── regime/                  # Market regime classification
│   ├── backtest/                # Backtesting engine, metrics, Monte Carlo, walk-forward
│   ├── paper_trading/           # Virtual portfolio simulator (V1/V2 comparison)
│   ├── research/                # Trade forensics, feature importance, pattern discovery
│   ├── trade_performance.py     # Trade Performance Analytics -- evaluates yesterday's
│   │                             # recommendations against today's OHLC (v2.0 feature)
│   ├── performance_excel.py     # Performance_Report_*.xlsx generator
│   ├── performance_dashboard_html.py  # performance_dashboard.html generator
│   ├── validation_report.py     # Self-validation report generator (v2.0.0 feature)
│   ├── health_monitor.py        # system_health.json / run outcome tracking
│   ├── notifications.py         # Telegram / Email / WhatsApp(placeholder) notification layer
│   ├── dashboard/                # Streamlit live dashboard app
│   └── utils/                    # Logger, DB session/models, trading calendar
├── tests/                       # pytest suite, mirrors src/ structure
├── docs/
│   └── OPERATIONS_RUNBOOK.md    # Scheduler setup, backup/recovery, credential rotation, troubleshooting
├── database/trading_system.db   # SQLite database
├── reports/                      # All generated output -- see §6 below
├── logs/                         # Rotating logs (10 MB × 5 backups)
├── data/                         # raw/processed data cache
├── scripts/                      # One-off maintenance/migration scripts
└── archive/, paper_trading_state/  # Paper-trading demo data and state
```

## 4. Running the System

```bash
python main.py             # interactive menu
python main.py --init      # initialize database only
python main.py --update-data
python main.py --screen
python main.py --backtest  # stub -- see the docstring in main.py's run_backtest()
python main.py --dashboard # prints the streamlit launch command
python main.py --auto      # full unattended daily workflow (see §5) -- what the scheduler runs
```

## 5. Scheduler Setup (summary)

Production runs `python main.py --auto` once per weekday via Windows Task Scheduler. Full setup steps, the exact recommended trigger time (16:00 IST, after NSE close), and verification steps are in **[`docs/OPERATIONS_RUNBOOK.md` §2](docs/OPERATIONS_RUNBOOK.md#2-windows-task-scheduler-setup)**. Key points:

- **Program/script**: the full path to `python.exe` from your environment (`python -c "import sys; print(sys.executable)"`), not the bare word `python`.
- **Arguments**: `main.py --auto`
- **Start in**: the project root (must be set, or relative paths like `reports/`/`logs/` resolve incorrectly).
- The run is idempotent — a retry after a transient failure will not create duplicate database rows or duplicate report entries.

## 6. How to Interpret Reports

Every artifact in `reports/` after a run:

| File | What it is |
|---|---|
| `daily_run_latest.json` / `daily_run_YYYYMMDD.json` | Full execution summary: symbols updated, screening results, warnings, exit status |
| `screening_latest.json` / `screening_YYYY-MM-DD.json` | That day's qualified setups from `MasterScreener` |
| `system_health.json` | Rolling health snapshot: consecutive failures, DB row count, disk/log warnings |
| `run_history.jsonl` | Append-only, one line per run — the only file in `reports/` never overwritten |
| `trade_performance_latest.json` / `trade_performance_YYYYMMDD.json` | Yesterday's recommendations evaluated against today's OHLC (§7 below) |
| `performance_history.csv` | Append-only ledger of every evaluated trade, ever — the source of truth the Excel/HTML reports are built from |
| `Performance_Report_YYYY_MM_DD.xlsx` | Human-readable performance report (§8 below) |
| `performance_dashboard.html` | Standalone, self-contained interactive dashboard (§9 below) — open directly in any browser, no server needed |
| `validation_report.json` | Self-check of the run itself (§10 below) — **start here** if something looks wrong |

### 7. Trade Performance Guide

`trade_performance.py` answers one question every day: *what actually happened to yesterday's recommendations?* For each symbol `MasterScreener` recommended the previous session, it checks today's actual OHLC and classifies the outcome:

- **NO_TRADE** — today's high never reached the recommended entry price; the trade was never "taken."
- **LOSS** — entry triggered, and the stop-loss was hit (checked before targets — a session that gaps through the stop is a real loss regardless of what else it cleared on paper, same convention as `src/backtest/execution.py`'s `simulate_exit()`).
- **WIN** — entry triggered and at least Target 1 was reached (priced at the furthest target actually reached that session).
- **OPEN** — entry triggered, neither stop nor any target was hit; marked-to-close for the day, still an open position going forward.

**Known design limitation, by choice**: this is a *single-day look-forward* — every recommendation is settled after one session, not tracked open across multiple days until it actually hits a target or stop. This is intentional and documented in the module's own docstring; a multi-day position tracker is the leading candidate for a future release (see the Roadmap in the release report).

### 8. Excel Report Guide (`Performance_Report_YYYY_MM_DD.xlsx`)

Seven sheets, generated fresh from `performance_history.csv` on every run:

1. **Executive Dashboard** — today's stats + all-time stats side by side (win rate, profit factor, average R, expectancy).
2. **Trade Log** — every evaluated trade ever, one row each, with conditional-formatting fills (green=WIN, red=LOSS, yellow=OPEN, grey=NO_TRADE), frozen header row, and an auto-filter.
3. **Winners** / 4. **Losers** / 5. **No Trade** — the Trade Log filtered to each outcome.
6. **Monthly Analytics** — win rate and trade count by calendar month.
7. **Charts** — embedded equity-curve and outcome-distribution charts.

### 9. Dashboard Guide (`performance_dashboard.html`)

A single, self-contained HTML file (Plotly loaded from CDN, no server or build step) with five KPI cards (Win Rate, Profit Factor, Average R, Wins/Losses, Open Trades) and charts covering: equity curve, rolling win rate, profit factor & expectancy over time, winner/loser distribution, monthly performance, sector performance (using the existing `SYMBOL_SECTOR_MAP`), and score-vs-win-rate. Responsive down to mobile widths. Just open the file in a browser — double-click it, or `file://` it directly.

This is separate from the live Streamlit app (`src/dashboard/app.py`, launched via `python main.py --dashboard`), whose Watchlist panel reads live `screening_latest.json` data; its other panels remain placeholders, unchanged by this release.

### 10. Validation Report Guide (`validation_report.json`) — new in v2.0.0

The last thing every `daily_auto_run()` does is cross-check that everything the run *claims* to have produced actually exists on disk and is non-trivial — not just "did the step's try/except avoid raising." Structure:

```json
{
  "overall_status": "PASS | PARTIAL | FAIL",
  "daily_auto_run_status": "SUCCESS | PARTIAL | FAILED",
  "execution_time_seconds": 17.6,
  "files_generated": [...], "files_missing": [...],
  "checks": {
    "Market Data": {"status": "PASS|PARTIAL|FAIL|SKIPPED", "detail": "..."},
    "Screening": {...}, "Trade Performance": {...}, "Excel": {...},
    "HTML": {...}, "Telegram": {...}, "Health Monitor": {...}
  },
  "warnings": [...], "errors": [...]
}
```

Read `overall_status` and `checks` first — a `SKIPPED` status (e.g. Telegram with no channel configured, or Trade Performance on day one before any history exists) is expected and not a fault, matching the same non-fatal design philosophy documented for the notification layer in the runbook. Only `FAIL` entries need investigation; `errors` lists exactly which of the seven subsystems failed and why, in plain language, without needing to parse the full log first.

Note this answers a narrower question than `daily_run_latest.json`'s top-level `exit_status`: a login failure correctly makes the *daily run* `PARTIAL`, while `validation_report.json` can still legitimately read `PASS` if every report that *was* supposed to be produced (screening ran on existing data, trade performance evaluated, Excel/HTML/health all wrote successfully) is genuinely healthy.

## 11. How to Restore / How to Recover

Full procedures are in **[`docs/OPERATIONS_RUNBOOK.md` §5–6](docs/OPERATIONS_RUNBOOK.md#5-backup-procedure)**. Summary:

- **Backup**: `database/trading_system.db` (copy while stopped, or via SQLite's `.backup`), `reports/*.json` + `run_history.jsonl` (safe to copy live), `.env` + `config/settings.py`, `paper_trading_state/`.
- **Restore a corrupted/lost database**: replace `database/trading_system.db` with the latest backup, then run `python -m pytest tests/ -k database` to confirm the schema matches.
- **Recover from a bad daily run**: `daily_auto_run()` is idempotent — just fix the root cause and re-run `python main.py --auto`. It will not duplicate rows or history entries.
- **Notification channel down**: never blocks the run by design; fix the channel whenever convenient.

## 12. Troubleshooting

1. **Start with `reports/validation_report.json`** (new in v2.0.0) — tells you in one place which of the seven subsystems actually produced valid output on the most recent run.
2. **Then `reports/daily_run_latest.json`** — the summarized run status, symbols updated, and warnings.
3. **Then `reports/system_health.json`** — is this a one-off or a pattern (`consecutive_failures`)?
4. **Then `logs/trading_system.log`** — full detail; search `ERROR` first.
5. **Reproduce manually**: `python main.py --auto` from an interactive shell shows the same thing the scheduler sees, with console output visible.

A full failure-mode table (login failures, partial runs, missing notifications, holiday runs, etc.) is in **[`docs/OPERATIONS_RUNBOOK.md` §9–10](docs/OPERATIONS_RUNBOOK.md#9-common-failures)**.

## 13. Testing

```bash
python -m pytest -q
```

Expected as of v2.0.0: **347 passed, 1 xfailed**. Run this after any environment change, dependency update, or before trusting a fresh deployment.

## 14. Release History

- **v1.0.0-rc1** — Core platform: data ingestion, screening, entry engines (V1/V2), backtesting, paper trading, daily automation, operational runbook.
- **v2.0.0** — Trade Performance Analytics (Excel + HTML reporting), self-validation report, code quality finalization pass. See `RC2_AUDIT_REPORT.md` and the v2.0.0 Release Report for full detail on what changed and what was verified.
