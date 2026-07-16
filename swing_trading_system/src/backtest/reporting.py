"""Chart generation for the M4 Research & Validation Framework's
reports. Every function here takes already-computed results (a
BacktestResult, PerformanceMetrics, FailureAnalysis, MonteCarloResult,
WalkForwardReport, SensitivityReport) and renders one chart to a PNG
file -- this module computes nothing new about the strategy, it only
visualizes numbers src/backtest's other modules already produced.

Matplotlib's non-interactive Agg backend is used throughout (this
project has no display), and every chart is written directly to disk
so it can be embedded in the M4 docx validation report.
"""
import os
from collections import defaultdict
from typing import Dict, List, Optional

import matplotlib
matplotlib.use("Agg")
import matplotlib.pyplot as plt
import matplotlib.dates as mdates
import numpy as np

from src.backtest.failure_analysis import FailureAnalysis, GroupStat, _group_stats
from src.backtest.metrics import PerformanceMetrics, drawdown_series
from src.backtest.models import BacktestResult
from src.backtest.montecarlo import MonteCarloResult

_FIG_DPI = 150


def _new_fig(figsize=(10, 5)):
    fig, ax = plt.subplots(figsize=figsize)
    return fig, ax


def equity_curve_chart(result: BacktestResult, out_path: str) -> str:
    """Strategy equity vs the equal-weight benchmark proxy, same axes,
    both starting from the same initial_capital so the lines are
    directly comparable (the Benchmark Comparison metric, visualized)."""
    fig, ax = _new_fig()
    dates = [p.as_of for p in result.equity_curve]
    equity = [p.equity for p in result.equity_curve]
    ax.plot(dates, equity, label="Strategy equity", color="#1f6feb", linewidth=1.5)
    if result.benchmark_equity_curve:
        b_dates = [p.as_of for p in result.benchmark_equity_curve]
        b_equity = [p.equity for p in result.benchmark_equity_curve]
        ax.plot(b_dates, b_equity, label="Benchmark (equal-weight NIFTY 50 proxy)",
                 color="#8b949e", linewidth=1.2, linestyle="--")
    ax.set_title("Equity Curve: Strategy vs Benchmark")
    ax.set_ylabel("Equity (Rs)")
    ax.legend(loc="upper left")
    ax.grid(alpha=0.3)
    fig.autofmt_xdate()
    fig.tight_layout()
    fig.savefig(out_path, dpi=_FIG_DPI)
    plt.close(fig)
    return out_path


def drawdown_curve_chart(result: BacktestResult, out_path: str) -> str:
    dd = drawdown_series(result.equity_curve)
    dates = [p.as_of for p in result.equity_curve]
    fig, ax = _new_fig()
    ax.fill_between(dates, dd, 0, color="#da3633", alpha=0.4)
    ax.plot(dates, dd, color="#da3633", linewidth=1.0)
    ax.invert_yaxis()
    ax.set_title("Drawdown Curve (running % decline from peak equity)")
    ax.set_ylabel("Drawdown %")
    ax.grid(alpha=0.3)
    fig.autofmt_xdate()
    fig.tight_layout()
    fig.savefig(out_path, dpi=_FIG_DPI)
    plt.close(fig)
    return out_path


def monthly_returns_heatmap(monthly_returns: Dict[str, float], out_path: str) -> str:
    """Year (rows) x Month (cols) heatmap of month-end-to-month-end %
    returns -- the raw values come from metrics.monthly_returns_table()."""
    by_year: Dict[str, Dict[int, float]] = defaultdict(dict)
    for key, val in monthly_returns.items():
        year, month = key.split("-")
        by_year[year][int(month)] = val
    years = sorted(by_year.keys())
    if not years:
        fig, ax = _new_fig((8, 2))
        ax.text(0.5, 0.5, "No monthly data", ha="center", va="center")
        ax.axis("off")
        fig.savefig(out_path, dpi=_FIG_DPI)
        plt.close(fig)
        return out_path

    grid = np.full((len(years), 12), np.nan)
    for i, y in enumerate(years):
        for m, v in by_year[y].items():
            grid[i, m - 1] = v

    fig, ax = _new_fig((12, 0.6 * len(years) + 1.5))
    masked = np.ma.masked_invalid(grid)
    vmax = np.nanmax(np.abs(grid)) if not np.all(np.isnan(grid)) else 1.0
    im = ax.imshow(masked, cmap="RdYlGn", vmin=-vmax, vmax=vmax, aspect="auto")
    ax.set_xticks(range(12))
    ax.set_xticklabels(["Jan", "Feb", "Mar", "Apr", "May", "Jun", "Jul", "Aug", "Sep", "Oct", "Nov", "Dec"])
    ax.set_yticks(range(len(years)))
    ax.set_yticklabels(years)
    for i in range(len(years)):
        for j in range(12):
            if not np.isnan(grid[i, j]):
                ax.text(j, i, f"{grid[i, j]:.1f}", ha="center", va="center", fontsize=8)
    ax.set_title("Monthly Returns Heatmap (%)")
    fig.colorbar(im, ax=ax, shrink=0.7, label="% return")
    fig.tight_layout()
    fig.savefig(out_path, dpi=_FIG_DPI)
    plt.close(fig)
    return out_path


def rolling_sharpe_chart(result: BacktestResult, out_path: str, window_days: int = 63) -> str:
    """Rolling annualized Sharpe over a `window_days` (~1 quarter)
    trailing window of daily equity returns -- shows whether the
    full-period Sharpe is a stable property or a few good/bad stretches."""
    curve = result.equity_curve
    dates = [p.as_of for p in curve][1:]
    rets = []
    for i in range(1, len(curve)):
        prev, cur = curve[i - 1].equity, curve[i].equity
        rets.append((cur - prev) / prev if prev > 0 else 0.0)

    rolling = []
    for i in range(len(rets)):
        if i + 1 < window_days:
            rolling.append(np.nan)
            continue
        window = rets[i + 1 - window_days:i + 1]
        std = np.std(window)
        rolling.append((np.mean(window) / std * np.sqrt(252)) if std > 0 else 0.0)

    fig, ax = _new_fig()
    ax.plot(dates, rolling, color="#8250df", linewidth=1.2)
    ax.axhline(0, color="#8b949e", linewidth=0.8, linestyle="--")
    ax.set_title(f"Rolling Sharpe Ratio ({window_days}-session trailing window)")
    ax.set_ylabel("Annualized Sharpe")
    ax.grid(alpha=0.3)
    fig.autofmt_xdate()
    fig.tight_layout()
    fig.savefig(out_path, dpi=_FIG_DPI)
    plt.close(fig)
    return out_path


def rolling_cagr_chart(result: BacktestResult, out_path: str, window_days: int = 126) -> str:
    """Rolling annualized return over a `window_days` (~6 month)
    trailing window of equity levels."""
    curve = result.equity_curve
    dates = [p.as_of for p in curve]
    rolling = []
    for i in range(len(curve)):
        if i + 1 < window_days:
            rolling.append(np.nan)
            continue
        start_eq = curve[i + 1 - window_days].equity
        end_eq = curve[i].equity
        days_elapsed = (curve[i].as_of - curve[i + 1 - window_days].as_of).days
        years = max(days_elapsed / 365.25, 1 / 365.25)
        if start_eq > 0 and end_eq > 0:
            rolling.append((((end_eq / start_eq) ** (1 / years)) - 1) * 100)
        else:
            rolling.append(np.nan)

    fig, ax = _new_fig()
    ax.plot(dates, rolling, color="#1a7f37", linewidth=1.2)
    ax.axhline(0, color="#8b949e", linewidth=0.8, linestyle="--")
    ax.set_title(f"Rolling CAGR ({window_days}-session trailing window)")
    ax.set_ylabel("Annualized Return %")
    ax.grid(alpha=0.3)
    fig.autofmt_xdate()
    fig.tight_layout()
    fig.savefig(out_path, dpi=_FIG_DPI)
    plt.close(fig)
    return out_path


def trade_distribution_chart(result: BacktestResult, out_path: str) -> str:
    """Histogram of per-trade net P&L (Rs) -- the shape behind win
    rate, expectancy, and largest win/loss."""
    pnls = [t.net_pnl for t in result.trades]
    fig, ax = _new_fig()
    if pnls:
        colors = ["#1a7f37" if p > 0 else "#da3633" for p in pnls]
        ax.hist([p for p in pnls if p > 0], bins=15, color="#1a7f37", alpha=0.7, label="Winning trades")
        ax.hist([p for p in pnls if p <= 0], bins=15, color="#da3633", alpha=0.7, label="Losing trades")
        ax.legend()
    else:
        ax.text(0.5, 0.5, "No trades", ha="center", va="center")
    ax.set_title("Trade P&L Distribution")
    ax.set_xlabel("Net P&L (Rs)")
    ax.set_ylabel("Trade count")
    ax.grid(alpha=0.3)
    fig.tight_layout()
    fig.savefig(out_path, dpi=_FIG_DPI)
    plt.close(fig)
    return out_path


def win_loss_distribution_chart(metrics: PerformanceMetrics, out_path: str) -> str:
    fig, axes = plt.subplots(1, 2, figsize=(10, 4))
    axes[0].bar(["Wins", "Losses"], [metrics.winning_trades, metrics.losing_trades],
                color=["#1a7f37", "#da3633"])
    axes[0].set_title(f"Win/Loss Count (win rate {metrics.win_rate_pct:.1f}%)")
    axes[0].grid(alpha=0.3, axis="y")

    axes[1].bar(["Avg Win", "Avg Loss", "Largest Win", "Largest Loss"],
                [metrics.avg_win_rs, -metrics.avg_loss_rs, metrics.largest_win_rs, metrics.largest_loss_rs],
                color=["#1a7f37", "#da3633", "#2ea043", "#f85149"])
    axes[1].set_title("Win/Loss Magnitude (Rs)")
    axes[1].grid(alpha=0.3, axis="y")
    fig.tight_layout()
    fig.savefig(out_path, dpi=_FIG_DPI)
    plt.close(fig)
    return out_path


def _group_bar_chart(groups: List[GroupStat], title: str, out_path: str) -> str:
    fig, ax = _new_fig((10, max(4, 0.4 * len(groups) + 1)))
    if groups:
        groups_sorted = sorted(groups, key=lambda g: g.total_net_pnl)
        labels = [f"{g.key} (n={g.trade_count})" for g in groups_sorted]
        values = [g.total_net_pnl for g in groups_sorted]
        colors = ["#da3633" if v < 0 else "#1a7f37" for v in values]
        ax.barh(labels, values, color=colors)
        ax.axvline(0, color="#8b949e", linewidth=0.8)
    else:
        ax.text(0.5, 0.5, "No trades", ha="center", va="center")
    ax.set_title(title)
    ax.set_xlabel("Total net P&L (Rs)")
    ax.grid(alpha=0.3, axis="x")
    fig.tight_layout()
    fig.savefig(out_path, dpi=_FIG_DPI)
    plt.close(fig)
    return out_path


def sector_performance_chart(result: BacktestResult, out_path: str) -> str:
    """All sectors (not just the worst 5 -- failure_analysis.py's
    worst_sectors is a top-N excerpt of the same underlying grouping
    reused here in full via its _group_stats helper)."""
    groups = _group_stats(result.trades, lambda t: t.sector, top_n=len(result.trades) or 1)
    return _group_bar_chart(groups, "Sector Performance (total net P&L)", out_path)


def regime_performance_chart(result: BacktestResult, out_path: str) -> str:
    groups = _group_stats(result.trades, lambda t: t.regime_at_entry, top_n=len(result.trades) or 1)
    return _group_bar_chart(groups, "Regime Performance (total net P&L by regime at entry)", out_path)


def risk_metrics_summary_chart(metrics: PerformanceMetrics, mc: Optional[MonteCarloResult], out_path: str) -> str:
    """A compact table image of the headline risk metrics -- meant to
    sit next to the equity curve in the report, not replace the full
    metrics table in the report text."""
    rows = [
        ("Sharpe Ratio", f"{metrics.sharpe_ratio:.2f}"),
        ("Sortino Ratio", f"{metrics.sortino_ratio:.2f}"),
        ("Calmar Ratio", f"{metrics.calmar_ratio:.2f}"),
        ("Max Drawdown", f"{metrics.max_drawdown_pct:.2f}% (Rs {metrics.max_drawdown_rs:,.0f})"),
        ("Recovery Factor", f"{metrics.recovery_factor:.2f}"),
        ("Annualized Volatility", f"{metrics.annualized_volatility_pct:.2f}%"),
        ("Profit Factor", f"{metrics.profit_factor:.2f}"),
        ("Expectancy / Trade", f"Rs {metrics.expectancy_rs:,.0f} ({metrics.expectancy_pct_of_capital:.3f}% of capital)"),
    ]
    if mc is not None:
        rows.append(("MC Probability of Ruin", f"{mc.probability_of_ruin_pct:.1f}%"))
        rows.append(("MC Median Return (p50)", f"{mc.final_return_pct_percentiles.get('p50', 0.0):.2f}%"))
        rows.append(("MC 5th Percentile Return", f"{mc.final_return_pct_percentiles.get('p5', 0.0):.2f}%"))

    fig, ax = _new_fig((7, 0.42 * len(rows) + 1))
    ax.axis("off")
    table = ax.table(cellText=rows, colLabels=["Risk Metric", "Value"], loc="center", cellLoc="left")
    table.auto_set_font_size(False)
    table.set_fontsize(10)
    table.scale(1, 1.6)
    ax.set_title("Risk Metrics Summary", pad=20)
    fig.tight_layout()
    fig.savefig(out_path, dpi=_FIG_DPI)
    plt.close(fig)
    return out_path


def generate_all_charts(result: BacktestResult, metrics: PerformanceMetrics,
                         out_dir: str, mc: Optional[MonteCarloResult] = None) -> Dict[str, str]:
    """Renders every M4-required chart into out_dir and returns a
    {chart_name: file_path} map for the docx report builder to embed."""
    os.makedirs(out_dir, exist_ok=True)
    paths = {}
    paths["equity_curve"] = equity_curve_chart(result, os.path.join(out_dir, "equity_curve.png"))
    paths["drawdown_curve"] = drawdown_curve_chart(result, os.path.join(out_dir, "drawdown_curve.png"))
    paths["monthly_returns_heatmap"] = monthly_returns_heatmap(metrics.monthly_returns,
                                                                os.path.join(out_dir, "monthly_returns_heatmap.png"))
    paths["rolling_sharpe"] = rolling_sharpe_chart(result, os.path.join(out_dir, "rolling_sharpe.png"))
    paths["rolling_cagr"] = rolling_cagr_chart(result, os.path.join(out_dir, "rolling_cagr.png"))
    paths["trade_distribution"] = trade_distribution_chart(result, os.path.join(out_dir, "trade_distribution.png"))
    paths["win_loss_distribution"] = win_loss_distribution_chart(metrics, os.path.join(out_dir, "win_loss_distribution.png"))
    paths["sector_performance"] = sector_performance_chart(result, os.path.join(out_dir, "sector_performance.png"))
    paths["regime_performance"] = regime_performance_chart(result, os.path.join(out_dir, "regime_performance.png"))
    paths["risk_metrics_summary"] = risk_metrics_summary_chart(metrics, mc, os.path.join(out_dir, "risk_metrics_summary.png"))
    return paths
