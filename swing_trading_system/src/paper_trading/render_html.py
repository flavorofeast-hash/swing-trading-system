"""Renders the dict produced by report.build_daily_report_data() into
a single, self-contained, professional-looking HTML file -- no
external assets, no build step, so a scheduled daily job can write it
straight to disk. HTML (not docx) is the deliberate choice for the
RECURRING artifact: this runs once per trading day and a docx would
require a Node + LibreOffice round trip on every single run, which is
unnecessary overhead for something meant to be regenerated daily
rather than read once as a milestone narrative. See the M4.9
completion report for the reasoning in full.
"""
from typing import Dict

from src.paper_trading.models import RecommendationRecord, VirtualPosition

_CSS = """
body { font-family: -apple-system, Segoe UI, Helvetica, Arial, sans-serif; background:#f4f5f7; color:#1f2430; margin:0; padding:32px; }
.container { max-width: 1100px; margin: 0 auto; }
h1 { font-size: 22px; margin-bottom:4px; }
.subtitle { color:#6b7280; margin-bottom:24px; font-size:14px; }
.grid { display:table; width:100%; table-layout:fixed; border-spacing:20px 0; margin-bottom:28px; }
.grid .card { display:table-cell; width:50%; vertical-align:top; }
.card { background:#fff; border-radius:10px; padding:18px 20px; box-shadow:0 1px 3px rgba(0,0,0,0.08); }
.card h2 { font-size:15px; margin:0 0 12px 0; color:#374151; border-bottom:1px solid #e5e7eb; padding-bottom:8px; }
.stat-row { width:100%; padding:4px 0; font-size:13px; overflow:hidden; }
.stat-row .label { color:#6b7280; float:left; }
.stat-row .value { font-weight:600; float:right; text-align:right; }
.pos { color:#0a7c3f; }
.neg { color:#c0392b; }
table { width:100%; border-collapse: collapse; font-size:12.5px; margin-top:8px; }
th { text-align:left; background:#eef1f6; color:#4b5563; padding:6px 8px; font-weight:600; }
td { padding:6px 8px; border-bottom:1px solid #eef0f3; }
tr:last-child td { border-bottom:none; }
.badge { display:inline-block; padding:2px 8px; border-radius:12px; font-size:11px; font-weight:600; }
.badge-v1 { background:#fde8e8; color:#b03434; }
.badge-v2 { background:#e6f0fd; color:#1a56b0; }
.badge-shared { background:#eef1e6; color:#556b2f; }
.section-title { font-size:17px; margin: 28px 0 12px 0; color:#1f2430; }
.promotion-banner { padding:14px 18px; border-radius:8px; font-weight:600; font-size:14px; margin-bottom:20px; }
.promotion-collecting { background:#fff7e6; color:#8a5a00; border:1px solid #f0d68a; }
.promotion-insufficient { background:#f1f2f4; color:#4b5563; border:1px solid #d9dce1; }
.promotion-strengthened { background:#e6f7ec; color:#0a7c3f; border:1px solid #9fe3b8; }
.promotion-weakened { background:#fdeaea; color:#b03434; border:1px solid #f3b3b3; }
.empty { color:#9ca3af; font-style:italic; padding:8px 0; font-size:13px; }
.footer-note { font-size:11.5px; color:#9ca3af; margin-top:30px; border-top:1px solid #e5e7eb; padding-top:12px; }
"""


def _fmt_money(v):
    return f"Rs {v:,.0f}" if v is not None else "--"


def _fmt_pct(v, digits=1):
    return f"{v:.{digits}f}%" if v is not None else "--"


def _pnl_class(v):
    return "pos" if (v or 0) >= 0 else "neg"


def _rec_row(r: RecommendationRecord, badge_class: str) -> str:
    outcome = r.outcome or ("Open" if r.status == "OPENED" else r.status.replace("_", " ").title())
    return f"""<tr>
      <td><span class="badge {badge_class}">{r.engine}</span></td>
      <td>{r.symbol}</td>
      <td>{r.sector}</td>
      <td>{r.regime}</td>
      <td>{r.entry:.2f}</td>
      <td>{r.stop:.2f}</td>
      <td>{r.target_1:.2f}</td>
      <td>{r.confidence}</td>
      <td>{r.risk_reward:.2f}</td>
      <td>{r.expected_holding_period_days[0]}-{r.expected_holding_period_days[1]}d</td>
      <td>{outcome}</td>
    </tr>"""


def _position_row(p: VirtualPosition) -> str:
    return f"""<tr>
      <td>{p.symbol}</td><td>{p.sector}</td><td>{p.entry_date.isoformat()}</td>
      <td>{p.entry_price:.2f}</td><td>{p.effective_stop:.2f}</td><td>{p.target_1:.2f}</td>
      <td>{p.shares}</td><td>{p.confidence_at_entry}</td>
    </tr>"""


def _metrics_rows(m) -> str:
    if m is None:
        return '<tr><td colspan="2" class="empty">No closed paper trades yet</td></tr>'
    rows = [
        ("Trades", str(m.total_trades)), ("Win rate", _fmt_pct(m.win_rate_pct)),
        ("Profit factor", f"{m.profit_factor:.2f}"), ("Expectancy/trade", _fmt_money(m.expectancy_rs)),
        ("CAGR", _fmt_pct(m.cagr_pct)), ("Sharpe", f"{m.sharpe_ratio:.2f}"),
        ("Max drawdown", _fmt_pct(m.max_drawdown_pct)), ("Avg holding days", f"{m.avg_holding_days:.1f}"),
    ]
    return "".join(f'<tr><td class="label">{k}</td><td class="value">{v}</td></tr>' for k, v in rows)


def _promotion_class(stage: str) -> str:
    if stage.startswith("INSUFFICIENT"):
        return "promotion-insufficient"
    if stage.startswith("EVIDENCE STRENGTHENED"):
        return "promotion-strengthened"
    if stage.startswith("EVIDENCE WEAKENED"):
        return "promotion-weakened"
    return "promotion-collecting"


def render_daily_report_html(data: Dict, is_demo: bool = False) -> str:
    as_of = data["as_of"]
    promo = data["promotion"]
    v1p, v2p = data["v1_portfolio"], data["v2_portfolio"]

    demo_banner = ""
    if is_demo:
        demo_banner = ('<div class="promotion-banner promotion-insufficient">DEMONSTRATION RUN -- this report '
                        'was generated by replaying already-known historical data to validate the pipeline. '
                        'It is NOT new, independent paper-trading evidence.</div>')

    rec_rows = "".join(_rec_row(r, "badge-v1") for r in data["v1_recommendations_today"]) + \
               "".join(_rec_row(r, "badge-v2") for r in data["v2_recommendations_today"])
    if not rec_rows:
        rec_rows = '<tr><td colspan="11" class="empty">No recommendations from either engine today</td></tr>'

    shared_html = ("".join(f'<span class="badge badge-shared">{s}</span> ' for s in data["shared_symbols"])
                   or '<span class="empty">None</span>')
    v1_unique_html = ("".join(f'<span class="badge badge-v1">{s}</span> ' for s in data["v1_unique_symbols"])
                      or '<span class="empty">None</span>')
    v2_unique_html = ("".join(f'<span class="badge badge-v2">{s}</span> ' for s in data["v2_unique_symbols"])
                      or '<span class="empty">None</span>')

    v1_pos_rows = "".join(_position_row(p) for p in v1p["open_positions"]) or \
        '<tr><td colspan="8" class="empty">No open V1 positions</td></tr>'
    v2_pos_rows = "".join(_position_row(p) for p in v2p["open_positions"]) or \
        '<tr><td colspan="8" class="empty">No open V2 positions</td></tr>'

    z = promo["win_rate_z_test"]
    boot = promo["bootstrap_pnl_ci"]
    sizes = promo["sample_size_progress"]
    z_html = (f"Win rate: V1 {z['p1']*100:.1f}% (n={z['n1']}) vs. V2 {z['p2']*100:.1f}% (n={z['n2']}) "
              f"-- z-test p-value {z['p_value']:.3f}" if z else "Not enough closed trades yet for a win-rate test")
    boot_html = (f"Bootstrap 95% CI on mean P&L gap (V2-V1): Rs {boot['ci95'][0]:,.0f} to Rs {boot['ci95'][1]:,.0f}"
                 + (" (includes zero)" if boot["includes_zero"] else " (excludes zero)")
                 if boot else "Not enough closed trades yet for a bootstrap CI")
    size_rows = "".join(
        f'<tr><td class="label">{int(p*100)}% power</td>'
        f'<td class="value">{v["current_binding_n"]}/{v["required_per_engine"]} trades ({v["pct_complete"]}%)</td></tr>'
        for p, v in sizes.items()
    )

    html = f"""<!DOCTYPE html>
<html><head><meta charset="utf-8"><title>Paper Trading Daily Report -- {as_of.isoformat()}</title>
<style>{_CSS}</style></head>
<body><div class="container">
<h1>Paper Trading Daily Report</h1>
<div class="subtitle">Entry Engine V1 vs. V2 -- {as_of.isoformat()} -- controlled, no real trades executed</div>
{demo_banner}
<div class="promotion-banner {_promotion_class(promo['stage'])}">{promo['stage']}</div>

<div class="section-title">Today's Recommendations</div>
<div class="card">
<table><thead><tr><th>Engine</th><th>Symbol</th><th>Sector</th><th>Regime</th><th>Entry</th><th>Stop</th>
<th>Target 1</th><th>Confidence</th><th>R:R</th><th>Expected Hold</th><th>Status/Outcome</th></tr></thead>
<tbody>{rec_rows}</tbody></table>
</div>

<div class="grid" style="margin-top:20px;">
<div class="card"><h2>Shared Recommendations (both engines)</h2>{shared_html}</div>
<div class="card"><h2>V1-only / V2-only Recommendations</h2>
<div style="margin-bottom:8px;"><strong>V1 only:</strong> {v1_unique_html}</div>
<div><strong>V2 only:</strong> {v2_unique_html}</div>
</div>
</div>

<div class="section-title">Virtual Portfolios</div>
<div class="grid">
<div class="card"><h2>V1 Portfolio</h2>
<div class="stat-row"><span class="label">Cash</span><span class="value">{_fmt_money(v1p['cash'])}</span></div>
<div class="stat-row"><span class="label">Equity today</span><span class="value">{_fmt_money(v1p['equity_today'].equity if v1p['equity_today'] else None)}</span></div>
<div class="stat-row"><span class="label">Open positions</span><span class="value">{len(v1p['open_positions'])}</span></div>
<div class="stat-row"><span class="label">Closed trades to date</span><span class="value">{v1p['closed_trades_count']}</span></div>
<table><thead><tr><th>Symbol</th><th>Sector</th><th>Entry Date</th><th>Entry</th><th>Stop</th><th>Target 1</th><th>Shares</th><th>Conf.</th></tr></thead>
<tbody>{v1_pos_rows}</tbody></table>
</div>
<div class="card"><h2>V2 Portfolio</h2>
<div class="stat-row"><span class="label">Cash</span><span class="value">{_fmt_money(v2p['cash'])}</span></div>
<div class="stat-row"><span class="label">Equity today</span><span class="value">{_fmt_money(v2p['equity_today'].equity if v2p['equity_today'] else None)}</span></div>
<div class="stat-row"><span class="label">Open positions</span><span class="value">{len(v2p['open_positions'])}</span></div>
<div class="stat-row"><span class="label">Closed trades to date</span><span class="value">{v2p['closed_trades_count']}</span></div>
<table><thead><tr><th>Symbol</th><th>Sector</th><th>Entry Date</th><th>Entry</th><th>Stop</th><th>Target 1</th><th>Shares</th><th>Conf.</th></tr></thead>
<tbody>{v2_pos_rows}</tbody></table>
</div>
</div>

<div class="section-title">Current Statistics (all closed paper trades to date)</div>
<div class="grid">
<div class="card"><h2>V1</h2><table>{_metrics_rows(data['v1_metrics'])}</table></div>
<div class="card"><h2>V2</h2><table>{_metrics_rows(data['v2_metrics'])}</table></div>
</div>

<div class="section-title">Promotion Criteria Dashboard</div>
<div class="card">
<div class="stat-row"><span class="label">{z_html}</span></div>
<div class="stat-row"><span class="label">{boot_html}</span></div>
<table style="margin-top:10px;"><thead><tr><th>Target confidence</th><th>Sample-size progress (binding engine)</th></tr></thead>
<tbody>{size_rows}</tbody></table>
</div>

<div class="footer-note">Generated by the M4.9 Paper Trading Engine. No real trades were executed. No engine
code, threshold, or parameter was changed to produce this report. Required-N reference thresholds are from
the M4.8 Statistical Robustness Study (Section 8).</div>
</div></body></html>"""
    return html
