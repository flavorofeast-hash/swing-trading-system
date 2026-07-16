"""Parameter sensitivity / robustness analysis.

M4's mandate is explicit: "Evaluate parameter stability. The objective
is robustness rather than optimization. Small parameter changes should
not produce dramatically different results." This module does exactly
that and nothing more -- it never selects, keeps, or recommends a
perturbed value; it only measures how much the headline metrics move
when a threshold is nudged, and reports that movement plainly.

Method: each of config.SENSITIVITY_PARAMETERS (five src/selection/
config.py thresholds already used, unmodified, by the M3 filter/scoring/
risk pipeline: TREND_MIN_ADX, MOMENTUM_RSI_FLOOR, MOMENTUM_RSI_CEILING,
RISK_MIN_REWARD_RATIO, MIN_COMPOSITE_SCORE_TO_RANK) is perturbed, one at
a time, by each of config.SENSITIVITY_PERTURBATION_PCTS (+-10%, +-20%),
holding every other parameter at its M3-approved value. The full
backtest is re-run for that single-parameter variant and the resulting
metrics are compared against the baseline (unperturbed) run.

This is NOT a parameter search: variants are never compared against
each other to find a "better" setting, only against the single fixed
baseline, and no perturbed value is ever written back into
src/selection/config.py. Every variant temporarily monkeypatches the
live module attribute (src.selection.config.<PARAM>) for the duration
of one run and restores the original value immediately afterward
(try/finally) -- this works because every M3 filter/scoring/risk
function reads config.<PARAM> live at call time (`config.TREND_MIN_ADX`,
etc.), never a value cached on an instance at construction, so the
perturbation is genuinely exercised through the unmodified M3 code
path, not a parallel/duplicated calculation.

Performance note: the underlying price data does not change between
variants (only a selection threshold does), so a single already-loaded
BacktestDataFeed is reused across every variant -- the ~500-session
bulk load and breadth/AD/NH-NL/volume-breadth precomputation
(src/backtest/data_feed.py's load(), guarded by self._loaded) happens
once, not once per variant.
"""
from dataclasses import dataclass, field
from typing import List, Optional

from src.backtest import config as bt_config
from src.backtest.data_feed import BacktestDataFeed
from src.backtest.engine import BacktestEngine
from src.backtest.metrics import PerformanceMetrics, compute_metrics
from src.backtest.models import BacktestResult
from src.selection import config as sel_config


@dataclass
class SensitivityVariantResult:
    parameter: str
    perturbation_pct: float
    original_value: float
    perturbed_value: float
    metrics: PerformanceMetrics
    cagr_delta_pct_points: float          # variant.cagr_pct - baseline.cagr_pct
    sharpe_delta: float
    total_return_delta_pct_points: float
    num_trades_delta: int


@dataclass
class ParameterSensitivity:
    parameter: str
    baseline_value: float
    variants: List[SensitivityVariantResult] = field(default_factory=list)
    max_abs_cagr_delta: float = 0.0       # largest |delta| across this parameter's variants
    max_abs_sharpe_delta: float = 0.0
    verdict: str = ""                      # short plain-language robust/fragile note for this parameter


@dataclass
class SensitivityReport:
    baseline_metrics: PerformanceMetrics
    parameters: List[ParameterSensitivity] = field(default_factory=list)
    overall_verdict: str = ""
    warnings: List[str] = field(default_factory=list)


def _run_variant(data_feed: BacktestDataFeed, capital: float,
                  parameter: str, perturbation_pct: float,
                  baseline_metrics: PerformanceMetrics) -> SensitivityVariantResult:
    original_value = getattr(sel_config, parameter)
    perturbed_value = original_value * (1 + perturbation_pct)
    setattr(sel_config, parameter, perturbed_value)
    try:
        engine = BacktestEngine(capital=capital, data_feed=data_feed)
        result = engine.run()
    finally:
        setattr(sel_config, parameter, original_value)

    m = compute_metrics(result)
    return SensitivityVariantResult(
        parameter=parameter, perturbation_pct=perturbation_pct,
        original_value=original_value, perturbed_value=perturbed_value, metrics=m,
        cagr_delta_pct_points=m.cagr_pct - baseline_metrics.cagr_pct,
        sharpe_delta=m.sharpe_ratio - baseline_metrics.sharpe_ratio,
        total_return_delta_pct_points=m.total_return_pct - baseline_metrics.total_return_pct,
        num_trades_delta=m.total_trades - baseline_metrics.total_trades,
    )


def run_sensitivity_for_parameter(data_feed: BacktestDataFeed, capital: float,
                                   parameter: str, baseline_metrics: PerformanceMetrics,
                                   perturbations=bt_config.SENSITIVITY_PERTURBATION_PCTS) -> ParameterSensitivity:
    """Runs every perturbation for a single parameter. Exposed
    standalone (rather than only inside run_full_sensitivity_analysis)
    because a full 5-parameter x 4-perturbation sweep is 20 backtest
    runs -- this project's sandbox executes each backtest run in a
    time-boxed shell call, so the sweep was actually driven one
    parameter (4 variants) at a time across several calls, checkpointing
    each ParameterSensitivity to disk before moving to the next
    parameter (see docs/M4 design doc, Section on Sensitivity Analysis)."""
    baseline_value = getattr(sel_config, parameter)
    variants = [
        _run_variant(data_feed, capital, parameter, pct, baseline_metrics)
        for pct in perturbations
    ]
    cagr_deltas = [abs(v.cagr_delta_pct_points) for v in variants]
    sharpe_deltas = [abs(v.sharpe_delta) for v in variants]
    max_cagr = max(cagr_deltas) if cagr_deltas else 0.0
    max_sharpe = max(sharpe_deltas) if sharpe_deltas else 0.0

    # Plain-language, non-optimizing verdict: this only describes how
    # much the metric moved, it never claims a perturbed value is better.
    if max_cagr >= 10.0 or max_sharpe >= 1.0:
        verdict = (f"FRAGILE: a +-10-20% change to {parameter} alone moves CAGR by up to "
                   f"{max_cagr:.1f} percentage points and Sharpe by up to {max_sharpe:.2f} -- "
                   f"the baseline result is sensitive to this threshold.")
    elif max_cagr >= 5.0 or max_sharpe >= 0.5:
        verdict = (f"MODERATELY SENSITIVE: {parameter} perturbations move CAGR by up to "
                   f"{max_cagr:.1f} points and Sharpe by up to {max_sharpe:.2f}.")
    else:
        verdict = (f"STABLE: {parameter} perturbations move CAGR by at most {max_cagr:.1f} "
                   f"points and Sharpe by at most {max_sharpe:.2f} -- the result does not "
                   f"appear to hinge on this specific threshold value.")

    return ParameterSensitivity(parameter=parameter, baseline_value=baseline_value, variants=variants,
                                 max_abs_cagr_delta=max_cagr, max_abs_sharpe_delta=max_sharpe, verdict=verdict)


def build_sensitivity_report(baseline_metrics: PerformanceMetrics,
                              parameter_results: List[ParameterSensitivity]) -> SensitivityReport:
    """Assembles the final report from already-computed per-parameter
    results (however many calls it took to produce them)."""
    warnings = []
    fragile = [p for p in parameter_results if p.verdict.startswith("FRAGILE")]
    if fragile:
        names = ", ".join(p.parameter for p in fragile)
        overall = (f"NOT ROBUST on parameter sensitivity: {names} show large swings "
                   f"(CAGR and/or Sharpe) under small ({'/'.join(f'{p*100:+.0f}%' for p in bt_config.SENSITIVITY_PERTURBATION_PCTS)}) "
                   f"perturbations. A strategy whose headline numbers depend this much on "
                   f"one threshold's exact value is not distinguishable from one that got "
                   f"lucky/unlucky with where that threshold happened to sit.")
    else:
        overall = ("No single tested parameter alone produces a large (>=10 CAGR points or "
                   ">=1.0 Sharpe) swing under a +-10-20% perturbation -- consistent with, "
                   "but not proof of, a robust rule set. See per-parameter verdicts for detail.")
    if len(parameter_results) < len(bt_config.SENSITIVITY_PARAMETERS):
        missing = set(bt_config.SENSITIVITY_PARAMETERS) - {p.parameter for p in parameter_results}
        warnings.append(f"Incomplete sweep: no result for {sorted(missing)}.")

    return SensitivityReport(baseline_metrics=baseline_metrics, parameters=parameter_results,
                              overall_verdict=overall, warnings=warnings)
