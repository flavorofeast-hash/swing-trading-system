"""Promotion-criteria evaluation: turns two engines' accumulated
virtual trades into the same kind of comparison M4.7/M4.8 already ran
on the historical backtest, so "is the evidence strengthening or
weakening" can be answered with the same validation framework the user
asked for, applied to genuinely new paper-trading data as it
accumulates.

to_backtest_result() adapts VirtualTrade/PaperEquityPoint into the
existing, unmodified src.backtest.models.Trade/EquityPoint/BacktestResult
so src.backtest.metrics.compute_metrics() -- unmodified -- can be
reused directly rather than re-deriving CAGR/Sharpe/drawdown a second,
possibly-inconsistent way.

The z-test / bootstrap / sample-size functions below are new (this
module owns them), but deliberately implemented the same way M4.7's
and M4.8's analysis scripts did: two-proportion z-test on win rate,
bootstrap CI on mean per-trade P&L, and the M4.8 power-analysis
required-N figures as fixed reference thresholds (203 / 272 / 330 / 470
trades per engine for 80/90/95/99% power) -- not recomputed here, since
recomputing them against a moving, still-tiny paper-trading sample
would produce a noisy, misleading target that jumps around; the M4.8
figures were themselves derived from the best available (M4.7) effect
size estimate and are treated as the standing bar until a large enough
paper-trading sample justifies revisiting them.
"""
import math
from typing import List, Optional

import numpy as np

from src.backtest.metrics import compute_metrics
from src.backtest.models import BacktestResult, EquityPoint, Trade
from src.paper_trading.models import PaperEquityPoint, VirtualTrade

# From M4.8 Section 8 (statistical power analysis) -- required trades
# per engine (equal-n design) to detect the M4.7-observed effect size
# (win rate 51.3% vs 37.5%) at each confidence level.
M48_REQUIRED_N_PER_ENGINE = {0.80: 203, 0.90: 272, 0.95: 330, 0.99: 470}


def to_backtest_trade(vt: VirtualTrade) -> Trade:
    return Trade(
        symbol=vt.symbol, entry_date=vt.entry_date, entry_price=vt.entry_price,
        exit_date=vt.exit_date, exit_price=vt.exit_price, shares=vt.shares,
        exit_reason=vt.exit_reason, stop_loss_initial=vt.stop_loss_initial,
        target_1=vt.target_1, target_2=vt.target_2, target_3=vt.target_3,
        planned_risk_reward=vt.planned_risk_reward, gross_pnl=vt.gross_pnl,
        entry_costs=vt.entry_costs, exit_costs=vt.exit_costs, net_pnl=vt.net_pnl,
        net_pnl_pct_of_allocation=vt.net_pnl_pct_of_allocation, holding_days=vt.holding_days,
        sector=vt.sector, regime_at_entry=vt.regime_at_entry,
        composite_score_at_entry=vt.composite_score_at_entry, confidence_at_entry=vt.confidence_at_entry,
        capital_at_risk=vt.capital_at_risk, partial_fill=vt.partial_fill, entry_gap_pct=vt.entry_gap_pct,
        dimension_scores_at_entry=vt.dimension_scores_at_entry,
    )


def to_backtest_result(trades: List[VirtualTrade], equity_curve: List[PaperEquityPoint],
                        initial_capital: float) -> BacktestResult:
    bt_trades = [to_backtest_trade(t) for t in trades]
    bt_curve = [EquityPoint(as_of=e.as_of, equity=e.equity, cash=e.cash, positions_value=e.positions_value,
                             open_positions=e.open_positions, regime=e.regime) for e in equity_curve]
    final_equity = bt_curve[-1].equity if bt_curve else initial_capital
    start = bt_curve[0].as_of if bt_curve else None
    end = bt_curve[-1].as_of if bt_curve else None
    return BacktestResult(start_date=start, end_date=end, initial_capital=initial_capital,
                           final_equity=final_equity, trades=bt_trades, equity_curve=bt_curve)


def performance_metrics(trades: List[VirtualTrade], equity_curve: List[PaperEquityPoint],
                         initial_capital: float):
    """Reuses src.backtest.metrics.compute_metrics unmodified."""
    result = to_backtest_result(trades, equity_curve, initial_capital)
    return compute_metrics(result)


def _norm_cdf(x: float) -> float:
    return 0.5 * (1.0 + math.erf(x / math.sqrt(2.0)))


def win_rate_z_test(v1_trades: List[VirtualTrade], v2_trades: List[VirtualTrade]) -> Optional[dict]:
    n1, n2 = len(v1_trades), len(v2_trades)
    if n1 < 2 or n2 < 2:
        return None
    x1 = sum(1 for t in v1_trades if t.is_win)
    x2 = sum(1 for t in v2_trades if t.is_win)
    p1, p2 = x1 / n1, x2 / n2
    pooled = (x1 + x2) / (n1 + n2)
    se = math.sqrt(pooled * (1 - pooled) * (1 / n1 + 1 / n2))
    if se == 0:
        return {"p1": p1, "p2": p2, "z": 0.0, "p_value": 1.0, "n1": n1, "n2": n2}
    z = (p2 - p1) / se
    p_value = 2 * (1 - _norm_cdf(abs(z)))
    return {"p1": p1, "p2": p2, "z": z, "p_value": p_value, "n1": n1, "n2": n2}


def bootstrap_mean_pnl_ci(v1_trades: List[VirtualTrade], v2_trades: List[VirtualTrade],
                           n_boot: int = 10000, seed: int = 42) -> Optional[dict]:
    n1, n2 = len(v1_trades), len(v2_trades)
    if n1 < 2 or n2 < 2:
        return None
    rng = np.random.default_rng(seed)
    pnl1 = np.array([t.net_pnl for t in v1_trades])
    pnl2 = np.array([t.net_pnl for t in v2_trades])
    diffs = np.empty(n_boot)
    for i in range(n_boot):
        b1 = pnl1[rng.integers(0, n1, n1)]
        b2 = pnl2[rng.integers(0, n2, n2)]
        diffs[i] = b2.mean() - b1.mean()
    return {
        "observed_diff": float(pnl2.mean() - pnl1.mean()),
        "ci95": (float(np.percentile(diffs, 2.5)), float(np.percentile(diffs, 97.5))),
        "includes_zero": bool(np.percentile(diffs, 2.5) <= 0 <= np.percentile(diffs, 97.5)),
    }


def sample_size_progress(n_v1: int, n_v2: int) -> dict:
    """Progress toward the M4.8 required-N thresholds, per engine
    (the smaller of the two engines' counts is the binding constraint
    in an equal-n power design)."""
    n_binding = min(n_v1, n_v2)
    out = {}
    for power, required in M48_REQUIRED_N_PER_ENGINE.items():
        out[power] = {
            "required_per_engine": required,
            "current_binding_n": n_binding,
            "pct_complete": min(100.0, round(100.0 * n_binding / required, 1)),
            "remaining": max(0, required - n_binding),
        }
    return out


def evaluate_promotion_criteria(v1_trades: List[VirtualTrade], v2_trades: List[VirtualTrade]) -> dict:
    """The dashboard the daily report renders. Deliberately does NOT
    output a promotion decision on its own -- M4.8's own finding was
    that decisions this consequential should not be automated off a
    single threshold crossing. It reports where the evidence currently
    stands against the M4.8 framework, using the same three signals
    that framework used: sample size vs. required N, win-rate
    significance, and the bootstrap P&L confidence interval."""
    z = win_rate_z_test(v1_trades, v2_trades)
    boot = bootstrap_mean_pnl_ci(v1_trades, v2_trades)
    sizes = sample_size_progress(len(v1_trades), len(v2_trades))

    if len(v1_trades) < 5 or len(v2_trades) < 5:
        stage = "INSUFFICIENT DATA -- too few paper trades to evaluate anything yet"
    elif sizes[0.80]["pct_complete"] < 100.0:
        stage = "COLLECTING -- below the 80%-power sample-size bar from M4.8; continue paper trading"
    elif z and z["p_value"] < 0.05 and boot and not boot["includes_zero"] and z["p2"] > z["p1"]:
        stage = "EVIDENCE STRENGTHENED -- sample size adequate and V2's edge is now statistically significant; prepare a limited-capital deployment proposal"
    elif z and z["p2"] < z["p1"]:
        stage = "EVIDENCE WEAKENED -- V2's win rate has fallen below V1's in paper trading; continue research, do not promote"
    else:
        stage = "INCONCLUSIVE -- sample size adequate for at least 80% power but the result is not yet statistically significant either way; continue collecting"

    return {"win_rate_z_test": z, "bootstrap_pnl_ci": boot, "sample_size_progress": sizes, "stage": stage}
