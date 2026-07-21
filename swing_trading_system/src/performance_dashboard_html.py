"""HTML dashboard generator for Trade Performance Analytics.

Reads reports/performance_history.csv and produces a single,
self-contained reports/performance_dashboard.html -- always
overwritten with the latest view (same "always current, not dated"
convention as reports/screening_latest.json feeding the Streamlit
dashboard's watchlist panel), not a new file per day.

Styling reuses src/paper_trading/render_html.py's card-based CSS
almost verbatim, so this reads as the same product line rather than a
one-off. Charts use Plotly (already a project dependency, already used
by src/dashboard/app.py) rendered as embedded <div>s via
fig.to_html(full_html=False, ...) -- no extra JS dependency beyond the
Plotly CDN script src/dashboard/app.py's plotly usage already implies.
"""
import sys
from datetime import date, datetime
from pathlib import Path
from typing import Optional

sys.path.insert(0, str(Path(__file__).parent.parent))

import pandas as pd
import plotly.graph_objects as go
from plotly.offline import plot as plotly_plot

from config.settings import REPORTS_DIR
from src.trade_performance import HISTORY_CSV_PATH
from src.utils.logger import get_logger

logger = get_logger("performance_dashboard_html")

DASHBOARD_PATH = REPORTS_DIR / "performance_dashboard.html"

# Same visual language as src/paper_trading/render_html.py's _CSS.
_CSS = """
body { font-family: -apple-system, Segoe UI, Helvetica, Arial, sans-serif; background:#f4f5f7; color:#1f2430; margin:0; padding:32px; }
.container { max-width: 1200px; margin: 0 auto; }
h1 { font-size: 22px; margin-bottom:4px; }
.subtitle { color:#6b7280; margin-bottom:24px; font-size:14px; }
/* RC2 audit fix: the original display:table/table-cell layout ignored
   margin (CSS spec: margin has no effect on table-cell boxes), so the
   intended gaps between cards/KPIs were silently not rendering, and a
   fixed-width table layout does not reflow on narrow viewports. Flexbox
   with flex-wrap fixes both: gap works as expected, and cards wrap to a
   single column instead of overflowing on mobile-width screens. */
.grid { display:flex; flex-wrap:wrap; gap:20px; margin-bottom:28px; }
.grid .card { flex:1 1 420px; }
.card { background:#fff; border-radius:10px; padding:18px 20px; box-shadow:0 1px 3px rgba(0,0,0,0.08); margin-bottom:20px; }
.card h2 { font-size:15px; margin:0 0 12px 0; color:#374151; border-bottom:1px solid #e5e7eb; padding-bottom:8px; }
.stat-row { width:100%; padding:4px 0; font-size:13px; overflow:hidden; }
.stat-row .label { color:#6b7280; float:left; }
.stat-row .value { font-weight:600; float:right; text-align:right; }
.pos { color:#0a7c3f; }
.neg { color:#c0392b; }
.kpi-grid { display:flex; flex-wrap:wrap; gap:12px; margin-bottom:24px; }
.kpi { flex:1 1 140px; background:#fff; border-radius:10px; padding:16px; text-align:center;
       box-shadow:0 1px 3px rgba(0,0,0,0.08); }
.kpi .kpi-value { font-size:24px; font-weight:700; }
.kpi .kpi-label { font-size:11px; color:#6b7280; margin-top:4px; text-transform:uppercase; letter-spacing:.03em; }
.section-title { font-size:17px; margin: 28px 0 12px 0; color:#1f2430; }
.empty { color:#9ca3af; font-style:italic; padding:8px 0; font-size:13px; }
.footer-note { font-size:11.5px; color:#9ca3af; margin-top:30px; border-top:1px solid #e5e7eb; padding-top:12px; }
@media (max-width: 600px) {
  body { padding:16px; }
  .kpi { flex-basis:45%; }
}
"""


_HISTORY_COLUMNS = [
    "eval_date", "rec_date", "symbol", "master_score", "setup_type",
    "entry_price", "stop_loss", "target_1", "target_2", "target_3",
    "entry_triggered", "stop_hit", "target1_hit", "target2_hit", "target3_hit",
    "outcome", "exit_price", "risk_multiple", "holding_days", "return_pct",
]


def _load_history(history_csv_path: Optional[Path] = None) -> pd.DataFrame:
    """RC2 audit fix: previously returned a bare, columnless pd.DataFrame()
    when performance_history.csv did not exist yet (day one of a fresh
    deployment, before any evaluation has ever run). Every _fig_*()
    function below indexes df["outcome"] unconditionally, so that bare
    empty frame raised KeyError: 'outcome' and silently broke dashboard
    generation on day one -- caught by _generate_downstream_reports()'s
    try/except so it didn't fail the daily run, but the dashboard file
    was never written. Always returning the correct (possibly 0-row)
    schema, matching src/performance_excel.py's _load_history(), fixes
    this for good rather than special-casing every chart function."""
    path = history_csv_path or HISTORY_CSV_PATH
    if not path.exists():
        return pd.DataFrame(columns=_HISTORY_COLUMNS)
    df = pd.read_csv(path)
    for bool_col in ("entry_triggered", "stop_hit", "target1_hit", "target2_hit", "target3_hit"):
        if bool_col in df.columns:
            df[bool_col] = df[bool_col].astype(str).str.lower().isin(["true", "1"])
    if not df.empty:
        df["eval_date"] = pd.to_datetime(df["eval_date"])
    return df


def _empty_fig(title: str) -> go.Figure:
    fig = go.Figure()
    fig.update_layout(title=title, height=320, annotations=[{
        "text": "Not enough data yet", "xref": "paper", "yref": "paper",
        "x": 0.5, "y": 0.5, "showarrow": False, "font": {"size": 13, "color": "#9ca3af"},
    }])
    return fig


def _to_div(fig: go.Figure, include_js: bool) -> str:
    return plotly_plot(fig, output_type="div", include_plotlyjs="cdn" if include_js else False)


def _fig_equity_curve(df: pd.DataFrame) -> go.Figure:
    closed = df[df["outcome"].isin(["WIN", "LOSS"])].sort_values("eval_date")
    if closed.empty:
        return _empty_fig("Equity Curve (Cumulative R)")
    cum_r = closed["risk_multiple"].astype(float).cumsum()
    fig = go.Figure(go.Scatter(x=closed["eval_date"], y=cum_r, mode="lines+markers",
                                line=dict(color="#1f77b4")))
    fig.update_layout(title="Equity Curve (Cumulative R)", height=320, yaxis_title="Cumulative R")
    return fig


def _fig_rolling_win_rate(df: pd.DataFrame, window: int = 10) -> go.Figure:
    closed = df[df["outcome"].isin(["WIN", "LOSS"])].sort_values("eval_date").copy()
    if closed.empty:
        return _empty_fig(f"Rolling Win Rate ({window}-trade)")
    closed["is_win"] = (closed["outcome"] == "WIN").astype(int)
    closed["rolling_win_rate"] = closed["is_win"].rolling(window, min_periods=1).mean() * 100
    fig = go.Figure(go.Scatter(x=closed["eval_date"], y=closed["rolling_win_rate"],
                                mode="lines", line=dict(color="#2ecc71")))
    fig.update_layout(title=f"Rolling Win Rate ({window}-trade)", height=320, yaxis_title="Win Rate %")
    return fig


def _fig_profit_factor_expectancy(df: pd.DataFrame) -> go.Figure:
    closed = df[df["outcome"].isin(["WIN", "LOSS"])]
    if closed.empty:
        return _empty_fig("Profit Factor & Expectancy")
    r = closed["risk_multiple"].astype(float)
    gross_win = r[r > 0].sum()
    gross_loss = abs(r[r < 0].sum())
    pf = (gross_win / gross_loss) if gross_loss > 0 else (gross_win if gross_win > 0 else 0)
    expectancy = r.mean()
    fig = go.Figure(go.Bar(x=["Profit Factor", "Expectancy (R)"], y=[pf, expectancy],
                            marker_color=["#1a56b0", "#0a7c3f" if expectancy >= 0 else "#c0392b"],
                            text=[f"{pf:.2f}", f"{expectancy:+.2f}"], textposition="auto"))
    fig.update_layout(title="Profit Factor & Expectancy", height=320)
    return fig


def _fig_monthly_performance(df: pd.DataFrame) -> go.Figure:
    closed = df[df["outcome"].isin(["WIN", "LOSS"])].copy()
    if closed.empty:
        return _empty_fig("Monthly Performance (Win Rate %)")
    closed["month"] = closed["eval_date"].dt.to_period("M").astype(str)
    # Grouping on a Series (not the full frame) rather than
    # .groupby(...).apply(lambda g: ...) avoids pandas' "operated on the
    # grouping columns" FutureWarning without depending on the
    # include_groups= kwarg (pandas 2.2+ only -- requirements.txt pins
    # pandas>=2.0.0, so a kwarg-based fix could break on older 2.x).
    monthly = closed.groupby("month")["outcome"].apply(
        lambda s: (s == "WIN").mean() * 100
    ).reset_index(name="win_rate")
    fig = go.Figure(go.Bar(x=monthly["month"], y=monthly["win_rate"], marker_color="#1a56b0",
                            text=[f"{v:.0f}%" for v in monthly["win_rate"]], textposition="auto"))
    fig.update_layout(title="Monthly Performance (Win Rate %)", height=320, yaxis_title="Win Rate %")
    return fig


def _fig_sector_performance(df: pd.DataFrame) -> go.Figure:
    from src.selection.config import SYMBOL_SECTOR_MAP
    closed = df[df["outcome"].isin(["WIN", "LOSS"])].copy()
    if closed.empty:
        return _empty_fig("Sector Performance (Win Rate %)")
    closed["clean_symbol"] = closed["symbol"].str.replace(".NS", "", regex=False)
    closed["sector"] = closed["clean_symbol"].map(SYMBOL_SECTOR_MAP).fillna("Unknown")
    sector_wr = closed.groupby("sector")["outcome"].apply(lambda s: (s == "WIN").mean() * 100).sort_values()
    fig = go.Figure(go.Bar(x=sector_wr.values, y=sector_wr.index, orientation="h", marker_color="#8a5a00",
                            text=[f"{v:.0f}%" for v in sector_wr.values], textposition="auto"))
    fig.update_layout(title="Sector Performance (Win Rate %)", height=max(320, 30 * len(sector_wr)),
                       xaxis_title="Win Rate %")
    return fig


def _fig_score_vs_winrate(df: pd.DataFrame) -> go.Figure:
    closed = df[df["outcome"].isin(["WIN", "LOSS"])].copy()
    if closed.empty:
        return _empty_fig("Master Score vs. Win %")
    bins = [0, 25, 30, 35, 40, 45, 100]
    labels = ["<25", "25-30", "30-35", "35-40", "40-45", "45+"]
    closed["score_bucket"] = pd.cut(closed["master_score"], bins=bins, labels=labels, right=False)
    grouped = closed.groupby("score_bucket", observed=True)["outcome"].apply(lambda s: (s == "WIN").mean() * 100)
    fig = go.Figure(go.Bar(x=grouped.index.astype(str), y=grouped.values, marker_color="#556b2f",
                            text=[f"{v:.0f}%" for v in grouped.values], textposition="auto"))
    fig.update_layout(title="Master Score vs. Win %", height=320, xaxis_title="Master Score bucket",
                       yaxis_title="Win Rate %")
    return fig


def _fig_distribution(df: pd.DataFrame, outcome: str, color: str) -> go.Figure:
    subset = df[df["outcome"] == outcome]
    title = f"Distribution of {'Winners' if outcome == 'WIN' else 'Losers'} (R-multiple)"
    if subset.empty:
        return _empty_fig(title)
    fig = go.Figure(go.Histogram(x=subset["risk_multiple"].astype(float), marker_color=color, nbinsx=15))
    fig.update_layout(title=title, height=320, xaxis_title="R-multiple", yaxis_title="Count")
    return fig


def _kpi_html(stats: dict) -> str:
    def kpi(label, value):
        return f'<div class="kpi"><div class="kpi-value">{value}</div><div class="kpi-label">{label}</div></div>'
    return (
        '<div class="kpi-grid">'
        + kpi("Win Rate", f"{stats['win_rate_pct']}%")
        + kpi("Profit Factor", stats["profit_factor"])
        + kpi("Average R", f"{stats['average_r']:+.2f}" if isinstance(stats["average_r"], (int, float)) else stats["average_r"])
        + kpi("Wins / Losses", f"{stats['wins']} / {stats['losses']}")
        + kpi("Open", stats["open_trades"])
        + "</div>"
    )


def generate_performance_dashboard(eval_date: Optional[date] = None, today_stats: Optional[dict] = None,
                                    history_csv_path: Optional[Path] = None,
                                    output_path: Optional[Path] = None) -> Optional[Path]:
    """Builds reports/performance_dashboard.html from the full
    performance_history.csv. Never raises -- returns None and logs on
    failure, matching every other best-effort report step.

    history_csv_path / output_path: optional overrides (default: the
    real HISTORY_CSV_PATH / DASHBOARD_PATH). RC2 audit fix -- this
    module used to only read its own module-level HISTORY_CSV_PATH
    constant, which meant a caller trying to redirect I/O for an
    isolated test (e.g. by reassigning trade_performance.HISTORY_CSV_PATH)
    had no effect here, since `from X import Y` binds a local name, not
    a live reference back to X's namespace. That gap caused a test
    during the RC2 audit to silently write to the REAL reports/
    directory instead of the intended isolated location. Explicit
    parameters make the dependency visible and overridable without
    relying on cross-module global-state monkeypatching."""
    eval_date = eval_date or date.today()
    out_path = output_path or DASHBOARD_PATH
    try:
        df = _load_history(history_csv_path)
        from src.trade_performance import compute_daily_statistics, TradeEvaluation
        if today_stats is None:
            if df.empty:
                today_stats = compute_daily_statistics([])
            else:
                today_df = df[df["eval_date"] == pd.Timestamp(eval_date)]
                trades = [TradeEvaluation(**{k: (row.get(k) if not pd.isna(row.get(k)) else None)
                                              for k in TradeEvaluation.__dataclass_fields__})
                          for _, row in today_df.iterrows()]
                today_stats = compute_daily_statistics(trades)

        charts = [
            _fig_equity_curve(df), _fig_rolling_win_rate(df), _fig_profit_factor_expectancy(df),
            _fig_monthly_performance(df), _fig_sector_performance(df), _fig_score_vs_winrate(df),
            _fig_distribution(df, "WIN", "#2ecc71"), _fig_distribution(df, "LOSS", "#e74c3c"),
        ]
        chart_divs = [_to_div(fig, include_js=(i == 0)) for i, fig in enumerate(charts)]

        empty_note = ""
        if df.empty:
            empty_note = ('<div class="card"><span class="empty">No performance history recorded yet -- '
                           'this dashboard will populate after the first Trade Performance evaluation runs.</span></div>')

        html = f"""<!DOCTYPE html>
<html><head><meta charset="utf-8"><meta name="viewport" content="width=device-width, initial-scale=1"><title>Trade Performance Dashboard -- {eval_date.isoformat()}</title>
<style>{_CSS}</style></head>
<body><div class="container">
<h1>Trade Performance Dashboard</h1>
<div class="subtitle">Swing Trading System -- evaluation date {eval_date.isoformat()}, generated {datetime.now().strftime('%Y-%m-%d %H:%M')}</div>

{_kpi_html(today_stats)}
{empty_note}

<div class="section-title">Equity &amp; Win Rate</div>
<div class="grid"><div class="card">{chart_divs[0]}</div><div class="card">{chart_divs[1]}</div></div>

<div class="section-title">Profit Factor, Expectancy &amp; Monthly Performance</div>
<div class="grid"><div class="card">{chart_divs[2]}</div><div class="card">{chart_divs[3]}</div></div>

<div class="section-title">Sector Performance &amp; Master Score vs. Win %</div>
<div class="grid"><div class="card">{chart_divs[4]}</div><div class="card">{chart_divs[5]}</div></div>

<div class="section-title">Distribution of Outcomes</div>
<div class="grid"><div class="card">{chart_divs[6]}</div><div class="card">{chart_divs[7]}</div></div>

<div class="footer-note">Generated by src/performance_dashboard_html.py from reports/performance_history.csv.
Single-day look-forward evaluation of MasterScreener recommendations -- see src/trade_performance.py's module
docstring for the entry-trigger and exit-priority conventions used.</div>
</div></body></html>"""

        out_path.parent.mkdir(parents=True, exist_ok=True)
        with open(out_path, "w", encoding="utf-8") as f:
            f.write(html)
        logger.info(f"performance_dashboard_html: wrote {out_path}")
        return out_path
    except Exception as e:
        logger.error(f"performance_dashboard_html: failed to generate dashboard: {e}")
        return None


def main():
    path = generate_performance_dashboard()
    print(f"HTML dashboard: {path}")


if __name__ == "__main__":
    main()
