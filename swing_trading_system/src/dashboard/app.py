import sys
from pathlib import Path
sys.path.insert(0, str(Path(__file__).parent.parent.parent))
import json
import streamlit as st
import pandas as pd
import numpy as np
import plotly.graph_objects as go
from datetime import datetime

st.set_page_config(page_title="Swing Trading System", page_icon="📈", layout="wide")

def render_header():
    st.title("🏛️ Swing Trading System")
    st.caption(f"{datetime.now().strftime('%A, %d %B %Y | %H:%M')}")

def render_market_health():
    st.subheader("🌍 Market Health")
    c1, c2, c3, c4, c5 = st.columns(5)
    c1.metric("Nifty 50", "24,500", "+0.8%")
    c2.metric("Bank Nifty", "52,100", "+1.2%")
    c3.metric("India VIX", "16.5", "-2.3%", delta_color="inverse")
    c4.metric("Breadth", "62%", "+5%")
    c5.metric("Regime", "BULLISH")

def render_portfolio():
    st.subheader("💼 Portfolio")
    c1, c2, c3, c4 = st.columns(4)
    c1.metric("Capital", "Rs.500,000")
    c2.metric("Deployed", "Rs.320,000", "64%")
    c3.metric("P&L", "Rs.45,000", "+9%")
    c4.metric("Positions", "5/10")

def _load_live_watchlist():
    """Read reports/screening_latest.json -- written by main.py's
    _persist_screening_results(), from both Menu Option 3 (Run Screening
    Engine) and the daily auto-run -- and shape it for display.

    MasterScreener.screen_universe() (src/screeners/master_screener.py)
    returns a flat, unranked-by-category list (every qualified setup's
    "setup_type" is currently the literal string "multi" -- there is no
    per-category classifier anywhere in the screening code). Splitting
    results into the four watchlist tabs below by category would mean
    inventing classification logic that does not exist today, which is
    out of scope for a Phase 5 "swap the data source, don't redesign or
    add features" change. So every tab shows the same live, ranked list
    until a real per-category screener exists.

    Returns (df, snapshot) on success, or (None, None) if no live
    snapshot has been generated yet (screening never run).
    """
    path = Path(__file__).parent.parent.parent / "reports" / "screening_latest.json"
    if not path.exists():
        return None, None
    try:
        with open(path) as f:
            snapshot = json.load(f)
    except Exception:
        return None, None

    results = snapshot.get("results", [])
    if not results:
        return pd.DataFrame(columns=["Symbol", "Score", "Setup", "Entry"]), snapshot

    df = pd.DataFrame([
        {
            "Symbol": r["symbol"].replace(".NS", ""),
            "Score": r["master_score"],
            "Setup": r["setup_type"],
            "Entry": f"Rs.{r['entry_price']:,.2f}",
        }
        for r in results
    ])
    return df, snapshot


def render_watchlists():
    st.subheader("🔍 Watchlists")
    df, snapshot = _load_live_watchlist()
    if df is None:
        st.info("No live screening data yet. Run Menu Option 3 (Run Screening Engine) "
                 "or Daily Auto Run to populate this.")
        return
    st.caption(
        f"Live data as of {snapshot.get('generated_at', 'unknown')} -- "
        f"{snapshot.get('qualified_count', len(df))} qualified setup(s)"
    )
    tabs = st.tabs(["Fresh Breakouts", "Near Breakouts", "VCP Ready", "Pullbacks"])
    for tab in tabs:
        with tab:
            if df.empty:
                st.write("No qualified setups today.")
            else:
                st.dataframe(df, use_container_width=True)

def render_charts():
    st.subheader("📈 Performance")
    c1, c2 = st.columns(2)
    with c1:
        dates = pd.date_range("2024-01-01", periods=180, freq="D")
        equity = 500000 * (1 + np.cumsum(np.random.randn(180) * 0.002 + 0.001))
        fig = go.Figure(go.Scatter(x=dates, y=equity, mode='lines', line=dict(color='#1f77b4')))
        fig.update_layout(title="Equity Curve", height=350)
        st.plotly_chart(fig, use_container_width=True)
    with c2:
        months = ["Jan", "Feb", "Mar", "Apr", "May", "Jun"]
        returns = [4.2, 3.8, 5.1, 2.9, 4.5, 3.2]
        colors = ['#2ecc71' if r > 0 else '#e74c3c' for r in returns]
        fig = go.Figure(go.Bar(x=months, y=returns, marker_color=colors, text=[f"{r}%" for r in returns], textposition='auto'))
        fig.update_layout(title="Monthly Returns", height=350)
        st.plotly_chart(fig, use_container_width=True)

def main():
    render_header()
    render_market_health()
    st.divider()
    render_portfolio()
    st.divider()
    render_watchlists()
    st.divider()
    render_charts()
    st.caption("Swing Trading System v1.0 | Educational purposes only")

if __name__ == "__main__":
    main()
