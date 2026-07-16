import sys
from pathlib import Path
sys.path.insert(0, str(Path(__file__).parent.parent.parent))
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

def render_watchlists():
    st.subheader("🔍 Watchlists")
    tabs = st.tabs(["Fresh Breakouts", "Near Breakouts", "VCP Ready", "Pullbacks"])
    for tab in tabs:
        with tab:
            df = pd.DataFrame({
                "Symbol": ["RELIANCE", "TCS", "INFY"],
                "Score": [92, 88, 85],
                "Setup": ["VCP", "Pullback", "Momentum"],
                "Entry": ["Rs.2,550", "Rs.4,200", "Rs.1,850"],
            })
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
