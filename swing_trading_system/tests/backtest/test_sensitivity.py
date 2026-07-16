"""Sensitivity analysis mechanics tests. A real variant run takes 30+
seconds against the live database (496 sessions x the full M2/M3
signal pipeline) -- that full sweep was actually executed and is
reported in the M4 validation report, not re-run here. What this
suite verifies instead is the mechanism a slow real run depends on
being correct: the monkeypatched src.selection.config attribute is
genuinely in effect during BacktestEngine.run() and is always restored
afterward (even on an exception), and the verdict/report assembly
logic classifies fragile vs stable parameters correctly. A fake
BacktestEngine stands in for the real one so this suite runs in a
fraction of a second and never touches the database.
"""
import pytest

from src.backtest import sensitivity
from src.selection import config as sel_config
from src.backtest.metrics import compute_metrics
from tests.backtest.scenario_helpers import make_result


class _FakeEngine:
    """Records the sel_config parameter value in effect at run() time
    -- proof the perturbation was actually live during the (fake) run,
    the same way it would be for a real BacktestEngine."""
    captured_values = []

    def __init__(self, capital, data_feed):
        self.capital = capital

    def run(self):
        _FakeEngine.captured_values.append(sel_config.TREND_MIN_ADX)
        return make_result(equity_values=[self.capital, self.capital * 1.01])


class _RaisingEngine:
    def __init__(self, capital, data_feed):
        pass

    def run(self):
        raise RuntimeError("boom")


def test_run_variant_applies_and_restores_parameter(monkeypatch):
    monkeypatch.setattr(sensitivity, "BacktestEngine", _FakeEngine)
    original = sel_config.TREND_MIN_ADX
    baseline_metrics = compute_metrics(make_result(equity_values=[100_000, 101_000]))

    _FakeEngine.captured_values.clear()
    variant = sensitivity._run_variant(data_feed=None, capital=100_000.0, parameter="TREND_MIN_ADX",
                                        perturbation_pct=0.1, baseline_metrics=baseline_metrics)

    assert sel_config.TREND_MIN_ADX == original                        # restored after the run
    assert _FakeEngine.captured_values[0] == pytest.approx(original * 1.1)   # was perturbed DURING the run
    assert variant.original_value == pytest.approx(original)
    assert variant.perturbed_value == pytest.approx(original * 1.1)


def test_run_variant_restores_parameter_even_if_engine_raises(monkeypatch):
    monkeypatch.setattr(sensitivity, "BacktestEngine", _RaisingEngine)
    original = sel_config.MOMENTUM_RSI_FLOOR
    baseline_metrics = compute_metrics(make_result(equity_values=[100_000, 101_000]))

    with pytest.raises(RuntimeError):
        sensitivity._run_variant(data_feed=None, capital=100_000.0, parameter="MOMENTUM_RSI_FLOOR",
                                  perturbation_pct=-0.2, baseline_metrics=baseline_metrics)

    assert sel_config.MOMENTUM_RSI_FLOOR == original


def test_run_variant_computes_deltas_against_baseline(monkeypatch):
    monkeypatch.setattr(sensitivity, "BacktestEngine", _FakeEngine)
    baseline_metrics = compute_metrics(make_result(equity_values=[100_000, 100_000]))  # flat, 0% baseline
    variant = sensitivity._run_variant(data_feed=None, capital=100_000.0, parameter="TREND_MIN_ADX",
                                        perturbation_pct=0.2, baseline_metrics=baseline_metrics)
    variant_metrics = variant.metrics
    assert variant.cagr_delta_pct_points == pytest.approx(variant_metrics.cagr_pct - baseline_metrics.cagr_pct)
    assert variant.total_return_delta_pct_points == pytest.approx(
        variant_metrics.total_return_pct - baseline_metrics.total_return_pct)


def test_build_sensitivity_report_flags_fragile_parameters():
    baseline_metrics = compute_metrics(make_result(equity_values=[100_000, 101_000]))
    fragile = sensitivity.ParameterSensitivity(
        parameter="RISK_MIN_REWARD_RATIO", baseline_value=2.0, variants=[],
        max_abs_cagr_delta=15.0, max_abs_sharpe_delta=1.5, verdict="FRAGILE: ...")
    stable = sensitivity.ParameterSensitivity(
        parameter="TREND_MIN_ADX", baseline_value=20.0, variants=[],
        max_abs_cagr_delta=1.0, max_abs_sharpe_delta=0.1, verdict="STABLE: ...")
    report = sensitivity.build_sensitivity_report(baseline_metrics, [fragile, stable])
    assert "NOT ROBUST" in report.overall_verdict
    assert "RISK_MIN_REWARD_RATIO" in report.overall_verdict


def test_build_sensitivity_report_no_fragile_parameters():
    baseline_metrics = compute_metrics(make_result(equity_values=[100_000, 101_000]))
    stable = sensitivity.ParameterSensitivity(
        parameter="TREND_MIN_ADX", baseline_value=20.0, variants=[],
        max_abs_cagr_delta=1.0, max_abs_sharpe_delta=0.1, verdict="STABLE: ...")
    report = sensitivity.build_sensitivity_report(baseline_metrics, [stable])
    assert "NOT ROBUST" not in report.overall_verdict


def test_build_sensitivity_report_warns_on_incomplete_sweep():
    baseline_metrics = compute_metrics(make_result(equity_values=[100_000, 101_000]))
    stable = sensitivity.ParameterSensitivity(
        parameter="TREND_MIN_ADX", baseline_value=20.0, variants=[],
        max_abs_cagr_delta=1.0, max_abs_sharpe_delta=0.1, verdict="STABLE: ...")
    report = sensitivity.build_sensitivity_report(baseline_metrics, [stable])
    assert report.warnings
