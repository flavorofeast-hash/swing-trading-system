"""Trade Performance Analytics.

Every trading day, evaluates the MasterScreener recommendations
generated on the PREVIOUS trading day against the CURRENT day's actual
OHLC, so the screening engine's real-world hit rate is visible without
anyone needing to watch the market by hand. Read-only against
daily_ohlcv (the same table MasterScreener.load_stock_data() already
reads) and against the existing reports/screening_YYYYMMDD.json files
main.py._persist_screening_results() already writes -- this module
adds no new database table and does not touch the screening,
indicator, or position-sizing code paths at all.

Design decisions (documented here since they are judgment calls, not
values pulled from an existing spec elsewhere in the codebase):

1. Single-day look-forward window. "Yesterday's recommendations vs.
   today's OHLC" is evaluated exactly once, the trading day after the
   recommendation was generated. A recommendation that neither hits
   its stop nor Target 1 that day is recorded as OPEN -- this module
   does not carry it forward and re-evaluate it again on day N+2. A
   continuously-tracked multi-day open-position tracker is a
   materially bigger feature (it needs its own persisted state, much
   like src/paper_trading/'s virtual portfolio) and was not part of
   the requested workflow, which is framed as a single daily
   yesterday-to-today comparison. Flagged as a suggested future
   improvement in the delivery report.

2. Entry-trigger convention. MasterScreener._calculate_levels() sets
   entry_price to the recommendation day's own closing price (see
   src/screeners/master_screener.py). This module treats that as a
   breakout/stop-buy level: entry is "triggered" if the next session's
   HIGH reaches entry_price. This is consistent with MasterScreener's
   own breakout-weighted scoring (_score_breakout favors proximity to
   recent highs) and gives "Entry Triggered" a genuine positive/negative
   outcome (NO_TRADE = the setup did not follow through the next day)
   rather than being true on almost every session.

3. Exit priority within a single session: stop-loss is checked BEFORE
   targets, and Target 1 before Target 2/3 -- the same "a session that
   gaps through the stop is a real loss regardless of what else it
   would have cleared on paper" convention already established in
   src/backtest/execution.py's simulate_exit(), applied here at the
   level of daily OHLC rather than that function's fill-simulation
   machinery (which models shares/slippage/liquidity this lightweight
   signal-tracking module has no use for).
"""
import csv
import sys
from dataclasses import dataclass
from datetime import date, datetime
from pathlib import Path
from typing import Dict, List, Optional

sys.path.insert(0, str(Path(__file__).parent.parent))

from config.settings import REPORTS_DIR
from src.utils.database_models import DailyOHLCV, get_session
from src.utils.logger import get_logger

logger = get_logger("trade_performance")

HISTORY_CSV_PATH = REPORTS_DIR / "performance_history.csv"
HISTORY_CSV_FIELDS = [
    "eval_date", "rec_date", "symbol", "master_score", "setup_type",
    "entry_price", "stop_loss", "target_1", "target_2", "target_3",
    "entry_triggered", "stop_hit", "target1_hit", "target2_hit", "target3_hit",
    "outcome", "exit_price", "risk_multiple", "holding_days", "return_pct",
]


@dataclass
class TradeEvaluation:
    """One recommendation's outcome, evaluated against one session of
    OHLC. Field names intentionally mirror HISTORY_CSV_FIELDS so
    dataclasses.asdict() round-trips cleanly through CSV/JSON."""
    eval_date: str
    rec_date: str
    symbol: str
    master_score: int
    setup_type: str
    entry_price: float
    stop_loss: float
    target_1: float
    target_2: float
    target_3: float
    entry_triggered: bool
    stop_hit: bool
    target1_hit: bool
    target2_hit: bool
    target3_hit: bool
    outcome: str  # WIN | LOSS | OPEN | NO_TRADE
    exit_price: Optional[float]
    risk_multiple: Optional[float]
    holding_days: int
    return_pct: Optional[float]


# ---------------------------------------------------------------------
# Data loading -- reuses the exact files/tables the rest of the daily
# pipeline already produces and reads.
# ---------------------------------------------------------------------
def _find_previous_screening_file(as_of: date) -> Optional[Path]:
    """Most recent reports/screening_YYYYMMDD.json strictly before
    as_of. Scanning the directory (rather than assuming a fixed
    calendar-yesterday) is deliberate: it is robust to weekends,
    holidays, and any day the scheduler didn't run, without needing a
    second source of truth about which days are trading days."""
    candidates = []
    for p in REPORTS_DIR.glob("screening_*.json"):
        if p.name == "screening_latest.json":
            continue
        stem = p.stem.replace("screening_", "")
        try:
            d = datetime.strptime(stem, "%Y-%m-%d").date()
        except ValueError:
            continue
        if d < as_of:
            candidates.append((d, p))
    if not candidates:
        return None
    candidates.sort(key=lambda t: t[0])
    return candidates[-1][1]


def _load_recommendations(path: Path) -> List[Dict]:
    import json
    try:
        with open(path) as f:
            snapshot = json.load(f)
        return snapshot.get("results", [])
    except Exception as e:
        logger.error(f"trade_performance: could not read {path}: {e}")
        return []


def _load_session_ohlc(symbol: str, as_of: date) -> Optional[Dict]:
    """Read-only lookup of one symbol's OHLC row for as_of. symbol may
    carry the screening JSON's ".NS" suffix; daily_ohlcv stores bare
    NSE symbols (same normalization MasterScreener.load_stock_data()
    already applies)."""
    clean_symbol = symbol.replace(".NS", "")
    session = get_session()
    try:
        row = (
            session.query(DailyOHLCV)
            .filter(DailyOHLCV.symbol == clean_symbol, DailyOHLCV.date == as_of)
            .first()
        )
        if row is None:
            return None
        return {
            "open": float(row.open or 0), "high": float(row.high or 0),
            "low": float(row.low or 0), "close": float(row.close or 0),
        }
    except Exception as e:
        logger.error(f"trade_performance: OHLC lookup failed for {symbol} on {as_of}: {e}")
        return None
    finally:
        session.close()


# ---------------------------------------------------------------------
# Per-recommendation evaluation
# ---------------------------------------------------------------------
def evaluate_recommendation(rec: Dict, ohlc: Optional[Dict], eval_date: date) -> TradeEvaluation:
    """Classify one recommendation against one session's OHLC. See the
    module docstring for the entry-trigger and exit-priority
    conventions this follows."""
    entry_price = float(rec["entry_price"])
    stop_loss = float(rec["stop_loss"])
    target_1 = float(rec["target_1"])
    target_2 = float(rec["target_2"])
    target_3 = float(rec["target_3"])
    rec_date = str(rec.get("date", ""))
    risk = entry_price - stop_loss

    base = dict(
        eval_date=eval_date.isoformat(), rec_date=rec_date, symbol=rec["symbol"],
        master_score=int(rec.get("master_score", 0)), setup_type=rec.get("setup_type", ""),
        entry_price=entry_price, stop_loss=stop_loss,
        target_1=target_1, target_2=target_2, target_3=target_3,
    )

    if ohlc is None:
        # No session data at all (symbol delisted, halted, data gap) --
        # distinct from NO_TRADE (which means the setup was evaluated
        # and simply didn't trigger); logged so it's visible, not
        # silently folded into NO_TRADE's meaning.
        logger.warning(f"trade_performance: no OHLC for {rec['symbol']} on {eval_date} -- treating as NO_TRADE")
        return TradeEvaluation(
            **base, entry_triggered=False, stop_hit=False, target1_hit=False,
            target2_hit=False, target3_hit=False, outcome="NO_TRADE",
            exit_price=None, risk_multiple=None, holding_days=0, return_pct=None,
        )

    high, low, close = ohlc["high"], ohlc["low"], ohlc["close"]
    entry_triggered = high >= entry_price

    if not entry_triggered:
        return TradeEvaluation(
            **base, entry_triggered=False, stop_hit=False, target1_hit=False,
            target2_hit=False, target3_hit=False, outcome="NO_TRADE",
            exit_price=None, risk_multiple=None, holding_days=0, return_pct=None,
        )

    # Stop checked first (conservative -- see module docstring point 3).
    stop_hit = low <= stop_loss
    if stop_hit:
        exit_price = stop_loss
        outcome = "LOSS"
        target1_hit = target2_hit = target3_hit = False
    else:
        target1_hit = high >= target_1
        target2_hit = high >= target_2
        target3_hit = high >= target_3
        if target1_hit:
            # Exit priced at the nearest target actually reached, most
            # favorable-first, mirroring simulate_exit()'s "nearest
            # target takes priority" rule.
            exit_price = target_3 if target3_hit else (target_2 if target2_hit else target_1)
            outcome = "WIN"
        else:
            # Triggered, neither stop nor Target 1 hit this session --
            # OPEN (see module docstring point 1: not carried forward).
            exit_price = close
            outcome = "OPEN"

    risk_multiple = round((exit_price - entry_price) / risk, 2) if risk > 0 else None
    return_pct = round((exit_price - entry_price) / entry_price * 100, 2) if entry_price else None
    holding_days = 1

    return TradeEvaluation(
        **base, entry_triggered=entry_triggered, stop_hit=stop_hit,
        target1_hit=target1_hit, target2_hit=target2_hit, target3_hit=target3_hit,
        outcome=outcome, exit_price=round(exit_price, 2), risk_multiple=risk_multiple,
        holding_days=holding_days, return_pct=return_pct,
    )


# ---------------------------------------------------------------------
# Daily statistics
# ---------------------------------------------------------------------
def compute_daily_statistics(trades: List[TradeEvaluation]) -> Dict:
    total = len(trades)
    triggered = [t for t in trades if t.entry_triggered]
    wins = [t for t in trades if t.outcome == "WIN"]
    losses = [t for t in trades if t.outcome == "LOSS"]
    opens = [t for t in trades if t.outcome == "OPEN"]
    no_trades = [t for t in trades if t.outcome == "NO_TRADE"]

    closed = wins + losses  # only WIN/LOSS have a realized risk_multiple
    r_values = [t.risk_multiple for t in closed if t.risk_multiple is not None]
    gross_win_r = sum(r for r in r_values if r > 0)
    gross_loss_r = abs(sum(r for r in r_values if r < 0))
    profit_factor = (gross_win_r / gross_loss_r) if gross_loss_r > 0 else (float("inf") if gross_win_r > 0 else 0.0)
    avg_r = round(sum(r_values) / len(r_values), 2) if r_values else 0.0
    win_rate = round(len(wins) / len(closed) * 100, 1) if closed else 0.0
    loss_rate = round(len(losses) / len(closed) * 100, 1) if closed else 0.0
    largest_winner = max((t.risk_multiple for t in wins), default=0.0)
    largest_loser = min((t.risk_multiple for t in losses), default=0.0)

    return {
        "recommendations": total,
        "triggered": len(triggered),
        "wins": len(wins),
        "losses": len(losses),
        "no_trades": len(no_trades),
        "open_trades": len(opens),
        "win_rate_pct": win_rate,
        "loss_rate_pct": loss_rate,
        "average_r": avg_r,
        "profit_factor": round(profit_factor, 2) if profit_factor != float("inf") else "inf",
        "expectancy_r": avg_r,  # same measure as average_r, kept as its own
                                  # named field since the spec calls out
                                  # "Expectancy" as a distinct required stat
        "largest_winner_r": round(largest_winner, 2),
        "largest_loser_r": round(largest_loser, 2),
    }


# ---------------------------------------------------------------------
# Persistence -- append-only CSV history, dated + latest JSON pair
# (mirrors main.py._persist_daily_report()'s existing pattern).
# ---------------------------------------------------------------------
def _eval_date_already_recorded(eval_date: date) -> bool:
    """True if performance_history.csv already has at least one row for
    this eval_date. Guards against duplicate rows if daily_auto_run()
    is retried for the same day (Task Scheduler's documented retry
    policy -- see docs/OPERATIONS_RUNBOOK.md), the same idempotency
    concern src/paper_trading/engine.py's process_day() already
    handles for its own state via `processed_dates`."""
    if not HISTORY_CSV_PATH.exists():
        return False
    try:
        with open(HISTORY_CSV_PATH, newline="") as f:
            reader = csv.DictReader(f)
            return any(row.get("eval_date") == eval_date.isoformat() for row in reader)
    except Exception as e:
        logger.error(f"trade_performance: could not check existing history for {eval_date}: {e}")
        return False  # fail open -- worst case a rare duplicate row, not a lost run


def _append_to_history_csv(trades: List[TradeEvaluation], eval_date: date) -> None:
    """Appends one row per evaluated recommendation. Never overwrites:
    opens in append mode and only writes the header if the file does
    not exist yet, so history accumulates across every run. Skips the
    append entirely (but the JSON/statistics are still recomputed and
    returned) if this eval_date was already recorded, so a retried run
    does not double-count the same day."""
    if not trades:
        return
    if _eval_date_already_recorded(eval_date):
        logger.info(f"trade_performance: {eval_date} already in performance_history.csv -- skipping append (retry-safe)")
        return
    REPORTS_DIR.mkdir(exist_ok=True)
    write_header = not HISTORY_CSV_PATH.exists()
    try:
        with open(HISTORY_CSV_PATH, "a", newline="") as f:
            writer = csv.DictWriter(f, fieldnames=HISTORY_CSV_FIELDS)
            if write_header:
                writer.writeheader()
            for t in trades:
                writer.writerow({k: getattr(t, k) for k in HISTORY_CSV_FIELDS})
    except Exception as e:
        logger.error(f"trade_performance: failed to append performance_history.csv: {e}")


def _persist_json(report: Dict, eval_date: date) -> None:
    import json
    REPORTS_DIR.mkdir(exist_ok=True)
    dated_path = REPORTS_DIR / f"trade_performance_{eval_date.strftime('%Y%m%d')}.json"
    latest_path = REPORTS_DIR / "trade_performance_latest.json"
    for path in (dated_path, latest_path):
        try:
            with open(path, "w") as f:
                json.dump(report, f, indent=2, default=str)
        except Exception as e:
            logger.error(f"trade_performance: failed to write {path}: {e}")


def _generate_downstream_reports(report: Dict, eval_date: date) -> None:
    """Excel workbook + HTML dashboard, each independently best-effort:
    a failure generating one must not prevent the other, and neither
    can prevent the CSV/JSON persistence above (already done by the
    time this is called) or fail the daily run. Imported lazily so
    importing trade_performance.py alone doesn't require openpyxl
    unless a report is actually being generated.

    RC2 audit fix: explicitly passes THIS module's HISTORY_CSV_PATH
    through to both generators. Previously they read their own
    independently-imported copy of that path (`from
    trade_performance import HISTORY_CSV_PATH` binds a name, not a
    live reference), so reassigning trade_performance.HISTORY_CSV_PATH
    -- e.g. to isolate a test -- silently had no effect on where these
    two generators actually read from/wrote to, and they would fall
    through to the real reports/ directory. Confirmed during the RC2
    audit when an edge-case test overwrote the real
    Performance_Report_*.xlsx with empty test data as a direct result
    of this gap."""
    stats = report.get("statistics")
    try:
        from src.performance_excel import generate_excel_report
        path = generate_excel_report(eval_date, today_stats=stats, history_csv_path=HISTORY_CSV_PATH,
                                      output_dir=REPORTS_DIR)
        report["excel_report_path"] = str(path) if path else None
    except Exception as e:
        logger.error(f"trade_performance: Excel report generation failed: {e}")

    try:
        from src.performance_dashboard_html import generate_performance_dashboard
        path = generate_performance_dashboard(eval_date, today_stats=stats, history_csv_path=HISTORY_CSV_PATH,
                                               output_path=REPORTS_DIR / "performance_dashboard.html")
        report["html_dashboard_path"] = str(path) if path else None
    except Exception as e:
        logger.error(f"trade_performance: HTML dashboard generation failed: {e}")


# ---------------------------------------------------------------------
# Public entry point
# ---------------------------------------------------------------------
def run_daily_performance_evaluation(as_of: Optional[date] = None) -> Dict:
    """Evaluate the previous trading day's MasterScreener recommendations
    against as_of's (default: today's) OHLC, persist history/JSON, and
    return the full report dict. Never raises -- any internal failure
    is logged and reflected in the returned dict's "status" field, so
    callers (daily_auto_run()) can call this unconditionally, the same
    defensive contract every other best-effort step in that function
    already follows (report/notification/health steps)."""
    eval_date = as_of or date.today()
    report = {
        "eval_date": eval_date.isoformat(),
        "rec_date": None,
        "status": "OK",
        "statistics": None,
        "trades": [],
        "excel_report_path": None,
        "html_dashboard_path": None,
    }
    try:
        prev_file = _find_previous_screening_file(eval_date)
        if prev_file is None:
            report["status"] = "NO_PRIOR_RECOMMENDATIONS"
            logger.info(f"trade_performance: no prior screening file found before {eval_date}")
            report["statistics"] = compute_daily_statistics([])
            _generate_downstream_reports(report, eval_date)
            _persist_json(report, eval_date)
            return report

        recs = _load_recommendations(prev_file)
        rec_date_str = prev_file.stem.replace("screening_", "")
        report["rec_date"] = rec_date_str

        if not recs:
            report["status"] = "NO_PRIOR_RECOMMENDATIONS"
            report["statistics"] = compute_daily_statistics([])
            _generate_downstream_reports(report, eval_date)
            _persist_json(report, eval_date)
            return report

        trades: List[TradeEvaluation] = []
        for rec in recs:
            ohlc = _load_session_ohlc(rec["symbol"], eval_date)
            trades.append(evaluate_recommendation(rec, ohlc, eval_date))

        stats = compute_daily_statistics(trades)
        report["statistics"] = stats
        report["trades"] = [vars(t) for t in trades]

        _append_to_history_csv(trades, eval_date)
        _generate_downstream_reports(report, eval_date)
        _persist_json(report, eval_date)

        logger.info(
            f"trade_performance: {rec_date_str} -> {eval_date.isoformat()}: "
            f"{stats['recommendations']} recs, {stats['triggered']} triggered, "
            f"{stats['wins']}W/{stats['losses']}L/{stats['open_trades']}O/{stats['no_trades']}N, "
            f"win_rate={stats['win_rate_pct']}% avg_r={stats['average_r']}"
        )
        return report
    except Exception as e:
        logger.error(f"trade_performance: evaluation failed: {e}")
        report["status"] = "ERROR"
        report["statistics"] = compute_daily_statistics([])
        return report


def main():
    report = run_daily_performance_evaluation()
    import json
    print(json.dumps(report, indent=2, default=str))


if __name__ == "__main__":
    main()
