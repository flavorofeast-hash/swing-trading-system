"""Excel report generator for Trade Performance Analytics.

Reads reports/performance_history.csv (the append-only history
src/trade_performance.py maintains) and produces a multi-sheet,
formatted workbook: reports/Performance_Report_YYYY_MM_DD.xlsx.

Kept in its own module rather than inside trade_performance.py for the
same reason src/paper_trading/report.py (data assembly) and
src/paper_trading/render_html.py (rendering) are separate: one module
computes/owns the data, format-specific renderers turn it into a
document. trade_performance.py calls generate_excel_report() as its
one public entry point here, the same way daily_auto_run() (main.py)
calls into src/health_monitor.py and src/notifications.py without
needing their internals.
"""
import sys
from datetime import date, datetime
from pathlib import Path
from typing import Optional

sys.path.insert(0, str(Path(__file__).parent.parent))

import pandas as pd
from openpyxl import Workbook
from openpyxl.chart import BarChart, LineChart, Reference
from openpyxl.formatting.rule import CellIsRule
from openpyxl.styles import Alignment, Border, Font, PatternFill, Side
from openpyxl.utils import get_column_letter
from openpyxl.worksheet.worksheet import Worksheet

from config.settings import REPORTS_DIR
from src.trade_performance import HISTORY_CSV_PATH
from src.utils.logger import get_logger

logger = get_logger("performance_excel")

# --- shared styling -----------------------------------------------------
_HEADER_FILL = PatternFill("solid", fgColor="1F2430")
_HEADER_FONT = Font(color="FFFFFF", bold=True, size=11)
_TITLE_FONT = Font(bold=True, size=16, color="1F2430")
_SUBTITLE_FONT = Font(size=10, color="6B7280")
_LABEL_FONT = Font(bold=True, size=11, color="374151")
_THIN_BORDER = Border(*(Side(style="thin", color="D9DCE1"),) * 4)

_OUTCOME_FILLS = {
    "WIN": PatternFill("solid", fgColor="C6EFCE"),
    "LOSS": PatternFill("solid", fgColor="FFC7CE"),
    "OPEN": PatternFill("solid", fgColor="FFEB9C"),
    "NO_TRADE": PatternFill("solid", fgColor="D9D9D9"),
}


def _style_header_row(ws: Worksheet, row: int = 1) -> None:
    for cell in ws[row]:
        if cell.value is None:
            continue
        cell.fill = _HEADER_FILL
        cell.font = _HEADER_FONT
        cell.alignment = Alignment(horizontal="center", vertical="center")


def _autofit_columns(ws: Worksheet) -> None:
    for col_cells in ws.columns:
        length = max((len(str(c.value)) for c in col_cells if c.value is not None), default=8)
        letter = get_column_letter(col_cells[0].column)
        ws.column_dimensions[letter].width = min(max(length + 2, 10), 40)


def _write_df_as_table(ws: Worksheet, df: pd.DataFrame, start_row: int = 1) -> int:
    """Writes df with a styled header row, freeze panes below it, and an
    autofilter over the full range. Returns the row index right after
    the table (for stacking more content below)."""
    for j, col in enumerate(df.columns, start=1):
        ws.cell(row=start_row, column=j, value=str(col))
    for i, (_, row) in enumerate(df.iterrows(), start=start_row + 1):
        for j, col in enumerate(df.columns, start=1):
            val = row[col]
            if isinstance(val, (bool,)):
                val = str(val)
            ws.cell(row=i, column=j, value=val)
    _style_header_row(ws, start_row)
    last_row = start_row + len(df)
    last_col = get_column_letter(len(df.columns))
    if last_row > start_row:
        ws.auto_filter.ref = f"A{start_row}:{last_col}{last_row}"
    ws.freeze_panes = f"A{start_row + 1}"
    return last_row + 1


def _apply_outcome_conditional_formatting(ws: Worksheet, df: pd.DataFrame, start_row: int = 1) -> None:
    if "outcome" not in df.columns or df.empty:
        return
    outcome_col = list(df.columns).index("outcome") + 1
    col_letter = get_column_letter(outcome_col)
    last_row = start_row + len(df)
    rng = f"{col_letter}{start_row + 1}:{col_letter}{last_row}"
    for outcome, fill in _OUTCOME_FILLS.items():
        ws.conditional_formatting.add(
            rng, CellIsRule(operator="equal", formula=[f'"{outcome}"'], fill=fill)
        )
        # Also shade the whole row so it reads at a glance, not just the
        # single outcome cell -- applied via a formula rule referencing
        # column A of each row against this sheet's outcome column.
    first_col_letter = "A"
    full_rng = f"{first_col_letter}{start_row + 1}:{get_column_letter(len(df.columns))}{last_row}"
    for outcome, fill in _OUTCOME_FILLS.items():
        ws.conditional_formatting.add(
            full_rng,
            CellIsRule(operator="equal", formula=[f'${col_letter}{start_row + 1}="{outcome}"'], fill=fill),
        )


_HISTORY_COLUMNS = [
    "eval_date", "rec_date", "symbol", "master_score", "setup_type",
    "entry_price", "stop_loss", "target_1", "target_2", "target_3",
    "entry_triggered", "stop_hit", "target1_hit", "target2_hit", "target3_hit",
    "outcome", "exit_price", "risk_multiple", "holding_days", "return_pct",
]


def _load_history(history_csv_path: Optional[Path] = None) -> pd.DataFrame:
    path = history_csv_path or HISTORY_CSV_PATH
    if not path.exists():
        return pd.DataFrame(columns=_HISTORY_COLUMNS)
    df = pd.read_csv(path)
    for bool_col in ("entry_triggered", "stop_hit", "target1_hit", "target2_hit", "target3_hit"):
        if bool_col in df.columns:
            df[bool_col] = df[bool_col].astype(str).str.lower().isin(["true", "1"])
    return df


# --- sheet builders -------------------------------------------------------
def _sheet_executive_dashboard(wb: Workbook, df: pd.DataFrame, eval_date: date, today_stats: dict) -> None:
    ws = wb.create_sheet("Executive Dashboard")
    ws["A1"] = "Swing Trading System -- Performance Report"
    ws["A1"].font = _TITLE_FONT
    ws["A2"] = f"Generated {datetime.now().strftime('%Y-%m-%d %H:%M')} -- evaluation date {eval_date.isoformat()}"
    ws["A2"].font = _SUBTITLE_FONT

    all_time = _stats_from_df(df)

    def _write_block(title, stats, start_row):
        ws.cell(row=start_row, column=1, value=title).font = _LABEL_FONT
        rows = [
            ("Recommendations", stats["recommendations"]), ("Triggered", stats["triggered"]),
            ("Wins", stats["wins"]), ("Losses", stats["losses"]),
            ("No Trade", stats["no_trades"]), ("Open", stats["open_trades"]),
            ("Win Rate %", stats["win_rate_pct"]), ("Loss Rate %", stats["loss_rate_pct"]),
            ("Average R", stats["average_r"]), ("Profit Factor", stats["profit_factor"]),
            ("Expectancy (R)", stats["expectancy_r"]),
            ("Largest Winner (R)", stats["largest_winner_r"]), ("Largest Loser (R)", stats["largest_loser_r"]),
        ]
        for i, (label, value) in enumerate(rows, start=start_row + 1):
            ws.cell(row=i, column=1, value=label)
            ws.cell(row=i, column=2, value=value)
        return start_row + len(rows) + 2

    next_row = _write_block("Today's Session", today_stats, 4)
    _write_block("All-Time (full history)", all_time, next_row)

    ws.column_dimensions["A"].width = 26
    ws.column_dimensions["B"].width = 16


def _stats_from_df(df: pd.DataFrame) -> dict:
    from src.trade_performance import compute_daily_statistics, TradeEvaluation
    if df.empty:
        trades = []
    else:
        trades = [TradeEvaluation(**{k: row.get(k) for k in TradeEvaluation.__dataclass_fields__})
                   for _, row in df.iterrows()]
    return compute_daily_statistics(trades)


def _sheet_trade_log(wb: Workbook, df: pd.DataFrame) -> None:
    ws = wb.create_sheet("Trade Log")
    if df.empty:
        ws["A1"] = "No trade history recorded yet."
        return
    _write_df_as_table(ws, df)
    _apply_outcome_conditional_formatting(ws, df)
    _autofit_columns(ws)


def _sheet_filtered(wb: Workbook, name: str, df: pd.DataFrame, outcome_filter) -> None:
    ws = wb.create_sheet(name)
    subset = df[df["outcome"].isin(outcome_filter)] if not df.empty else df
    if subset.empty:
        ws["A1"] = f"No {name.lower()} recorded yet."
        return
    _write_df_as_table(ws, subset)
    _apply_outcome_conditional_formatting(ws, subset)
    _autofit_columns(ws)


def _sheet_monthly_analytics(wb: Workbook, df: pd.DataFrame) -> None:
    ws = wb.create_sheet("Monthly Analytics")
    if df.empty:
        ws["A1"] = "No trade history recorded yet."
        return
    work = df.copy()
    work["month"] = pd.to_datetime(work["eval_date"]).dt.to_period("M").astype(str)
    rows = []
    for month, g in work.groupby("month"):
        stats = _stats_from_df(g)
        rows.append({"Month": month, **{
            "Recommendations": stats["recommendations"], "Triggered": stats["triggered"],
            "Wins": stats["wins"], "Losses": stats["losses"], "Open": stats["open_trades"],
            "No Trade": stats["no_trades"], "Win Rate %": stats["win_rate_pct"],
            "Average R": stats["average_r"], "Profit Factor": stats["profit_factor"],
        }})
    monthly_df = pd.DataFrame(rows).sort_values("Month")
    _write_df_as_table(ws, monthly_df)
    _autofit_columns(ws)

    if len(monthly_df) >= 1:
        chart = BarChart()
        chart.title = "Monthly Win Rate %"
        chart.y_axis.title = "Win Rate %"
        chart.x_axis.title = "Month"
        last_row = len(monthly_df) + 1
        win_rate_col = list(monthly_df.columns).index("Win Rate %") + 1
        data = Reference(ws, min_col=win_rate_col, min_row=1, max_row=last_row)
        cats = Reference(ws, min_col=1, min_row=2, max_row=last_row)
        chart.add_data(data, titles_from_data=True)
        chart.set_categories(cats)
        ws.add_chart(chart, f"A{last_row + 3}")


def _sheet_charts(wb: Workbook, df: pd.DataFrame) -> None:
    ws = wb.create_sheet("Charts")
    if df.empty:
        ws["A1"] = "No trade history recorded yet."
        return
    work = df.sort_values("eval_date").copy()
    closed = work[work["outcome"].isin(["WIN", "LOSS"])].copy()
    closed["cumulative_r"] = closed["risk_multiple"].astype(float).cumsum()

    ws["A1"] = "Eval Date"
    ws["B1"] = "Cumulative R"
    for i, (_, row) in enumerate(closed.iterrows(), start=2):
        ws.cell(row=i, column=1, value=str(row["eval_date"]))
        ws.cell(row=i, column=2, value=float(row["cumulative_r"]))
    _style_header_row(ws)

    if len(closed) >= 1:
        chart = LineChart()
        chart.title = "Cumulative R (Equity Curve, in R-multiples)"
        chart.y_axis.title = "Cumulative R"
        chart.x_axis.title = "Evaluation Date"
        last_row = len(closed) + 1
        data = Reference(ws, min_col=2, min_row=1, max_row=last_row)
        cats = Reference(ws, min_col=1, min_row=2, max_row=last_row)
        chart.add_data(data, titles_from_data=True)
        chart.set_categories(cats)
        ws.add_chart(chart, "D2")

    # Outcome distribution, a second small chart on the same sheet.
    outcome_counts = df["outcome"].value_counts().reindex(["WIN", "LOSS", "OPEN", "NO_TRADE"]).fillna(0)
    start = len(closed) + 4
    ws.cell(row=start, column=1, value="Outcome")
    ws.cell(row=start, column=2, value="Count")
    for i, (outcome, count) in enumerate(outcome_counts.items(), start=start + 1):
        ws.cell(row=i, column=1, value=outcome)
        ws.cell(row=i, column=2, value=int(count))
    bar = BarChart()
    bar.title = "Outcome Distribution"
    data = Reference(ws, min_col=2, min_row=start, max_row=start + len(outcome_counts))
    cats = Reference(ws, min_col=1, min_row=start + 1, max_row=start + len(outcome_counts))
    bar.add_data(data, titles_from_data=True)
    bar.set_categories(cats)
    ws.add_chart(bar, f"D{start}")

    _autofit_columns(ws)


# --- public entry point ---------------------------------------------------
def generate_excel_report(eval_date: Optional[date] = None, today_stats: Optional[dict] = None,
                           history_csv_path: Optional[Path] = None,
                           output_dir: Optional[Path] = None) -> Optional[Path]:
    """Builds reports/Performance_Report_YYYY_MM_DD.xlsx from the full
    performance_history.csv. Never raises -- returns None and logs on
    failure, so callers (trade_performance.run_daily_performance_evaluation)
    can treat this as best-effort, same as every other report step in
    the daily pipeline.

    history_csv_path / output_dir: optional overrides (default: the
    real HISTORY_CSV_PATH / REPORTS_DIR). RC2 audit fix -- see
    src/performance_dashboard_html.py's generate_performance_dashboard()
    docstring for why this needed to become an explicit parameter
    rather than relying on this module's own imported path constants."""
    eval_date = eval_date or date.today()
    out_dir = output_dir or REPORTS_DIR
    try:
        df = _load_history(history_csv_path)
        today_df = df[df["eval_date"] == eval_date.isoformat()] if not df.empty else df
        stats_today = today_stats or _stats_from_df(today_df)

        wb = Workbook()
        wb.remove(wb.active)  # drop the default blank sheet; we add named ones below

        _sheet_executive_dashboard(wb, df, eval_date, stats_today)
        _sheet_trade_log(wb, df)
        _sheet_filtered(wb, "Winners", df, ["WIN"])
        _sheet_filtered(wb, "Losers", df, ["LOSS"])
        _sheet_filtered(wb, "No Trade", df, ["NO_TRADE"])
        _sheet_monthly_analytics(wb, df)
        _sheet_charts(wb, df)

        out_dir.mkdir(parents=True, exist_ok=True)
        out_path = out_dir / f"Performance_Report_{eval_date.strftime('%Y_%m_%d')}.xlsx"
        wb.save(out_path)
        logger.info(f"performance_excel: wrote {out_path}")
        return out_path
    except Exception as e:
        logger.error(f"performance_excel: failed to generate Excel report: {e}")
        return None


def main():
    path = generate_excel_report()
    print(f"Excel report: {path}")


if __name__ == "__main__":
    main()
