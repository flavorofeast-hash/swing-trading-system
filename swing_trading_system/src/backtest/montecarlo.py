"""Monte Carlo robustness analysis via trade-level resampling: the
realized sequence of closed-trade P&L is resampled with replacement
many times, building alternate equity paths that could plausibly have
happened if the same trades had occurred in a different order (or a
different random draw from the same underlying distribution). This
answers "how much of the result depends on the specific order/luck of
these 56 trades" rather than "what would a different price path have
looked like" -- simulating realistic correlated 50-stock price paths
is a materially harder, separate research problem, out of scope here
(see Known Limitations).
"""
import random
from dataclasses import dataclass, field
from typing import Dict, List, Optional

from src.backtest import config
from src.backtest.models import Trade


@dataclass
class MonteCarloResult:
    num_simulations: int
    num_trades_resampled: int
    initial_capital: float
    final_return_pct_percentiles: Dict[str, float] = field(default_factory=dict)
    max_drawdown_pct_percentiles: Dict[str, float] = field(default_factory=dict)
    probability_of_ruin_pct: float = 0.0
    pct_paths_recovered: float = 0.0
    expected_recovery_trades: Optional[float] = None
    warnings: List[str] = field(default_factory=list)


def _percentiles(values: List[float], levels) -> Dict[str, float]:
    if not values:
        return {f"p{int(l*100)}": 0.0 for l in levels}
    s = sorted(values)
    n = len(s)
    out = {}
    for l in levels:
        idx = min(n - 1, max(0, int(round(l * (n - 1)))))
        out[f"p{int(l*100)}"] = s[idx]
    return out


def run_monte_carlo(trades: List[Trade], initial_capital: float,
                     num_simulations: int = config.MC_NUM_SIMULATIONS,
                     seed: int = config.MC_RANDOM_SEED) -> MonteCarloResult:
    if not trades:
        return MonteCarloResult(num_simulations=num_simulations, num_trades_resampled=0,
                                 initial_capital=initial_capital,
                                 warnings=["No trades to resample -- Monte Carlo not meaningful"])

    rng = random.Random(seed)
    pnls = [t.net_pnl for t in trades]
    n = len(pnls)

    final_returns: List[float] = []
    max_dds: List[float] = []
    ruin_count = 0
    recovered_count = 0
    recovery_lengths: List[int] = []

    for _ in range(num_simulations):
        sample = [rng.choice(pnls) for _ in range(n)]
        equity = initial_capital
        peak = equity
        max_dd = 0.0
        worst_trough_idx: Optional[int] = None
        worst_peak_value = equity
        peak_idx = 0

        for i, pnl in enumerate(sample):
            equity += pnl
            if equity > peak:
                peak = equity
                peak_idx = i
            dd = (peak - equity) / peak * 100 if peak > 0 else 0.0
            if dd > max_dd:
                max_dd = dd
                worst_trough_idx = i
                worst_peak_value = peak

        final_returns.append((equity - initial_capital) / initial_capital * 100)
        max_dds.append(max_dd)
        if max_dd >= config.MC_RUIN_THRESHOLD_DRAWDOWN_PCT:
            ruin_count += 1

        if worst_trough_idx is not None:
            # Replay from the trough forward, looking for the first
            # point equity climbs back to the pre-drawdown peak.
            equity_replay = initial_capital
            for i, pnl in enumerate(sample[:worst_trough_idx + 1]):
                equity_replay += pnl
            recovered_at = None
            equity_scan = equity_replay
            for j, pnl in enumerate(sample[worst_trough_idx + 1:], start=1):
                equity_scan += pnl
                if equity_scan >= worst_peak_value:
                    recovered_at = j
                    break
            if recovered_at is not None:
                recovered_count += 1
                recovery_lengths.append(recovered_at)

    levels = config.MC_CONFIDENCE_LEVELS
    return MonteCarloResult(
        num_simulations=num_simulations, num_trades_resampled=n, initial_capital=initial_capital,
        final_return_pct_percentiles=_percentiles(final_returns, levels),
        max_drawdown_pct_percentiles=_percentiles(max_dds, levels),
        probability_of_ruin_pct=(ruin_count / num_simulations * 100) if num_simulations else 0.0,
        pct_paths_recovered=(recovered_count / num_simulations * 100) if num_simulations else 0.0,
        expected_recovery_trades=(sum(recovery_lengths) / len(recovery_lengths)) if recovery_lengths else None,
    )
