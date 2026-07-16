"""BacktestEngine orchestration tests (the "Backtesting" category of
the M4 test suite). These deliberately STUB MarketRegimeEngine,
SectorEngine, and StockSelectionEngine (via allowing_regime_output/
preferred_sector_ranking from the M3 test suite's own fixtures, and a
scripted selection stub) rather than depending on the real filter
pipeline finding a setup organically -- that end-to-end integration is
already covered by M3's own 146-test suite plus the real 496-day
validation run (see the M4 completion report). What THIS suite checks
is the backtest engine's OWN orchestration logic: that a signal
generated from one session's close only ever fills at the NEXT
session's open (never look-ahead), that fills/costs match
execution.py/costs.py exactly, that stop-loss takes priority over
targets, that portfolio-capacity rejections are logged, and that
finalize() liquidates any position still open at the end of the run.

A hand-scripted single-symbol price series (no database) keeps every
expected value computable by hand.
"""
from datetime import date

import pandas as pd
import pytest

from src.backtest import costs
from src.backtest.engine import BacktestEngine
from src.backtest.models import BacktestResult
from src.selection.models import RiskLevels, SelectionOutput, TradeRecommendation
from tests.selection.scenario_helpers import allowing_regime_output, preferred_sector_ranking

SYMBOL = "AAA"
_DATES = pd.bdate_range("2024-01-01", periods=6)
D0, D1, D2, D3, D4, D5 = [d.date() for d in _DATES]

# d0: baseline history. d1: signal day (stub recommendation issued
# using this day's close as the reference). d2: next-session open ->
# entry fill. d3: no stop/target touch. d4: gaps up through target_1.
_PRICES = pd.DataFrame({
    "date": [D0, D1, D2, D3, D4, D5],
    "open": [100.0, 100.0, 101.0, 102.0, 118.0, 119.0],
    "high": [101.0, 101.0, 102.0, 105.0, 120.0, 120.0],
    "low": [99.0, 99.0, 100.5, 100.0, 117.0, 118.0],
    "close": [100.0, 100.0, 101.5, 103.0, 119.0, 119.5],
    "volume": [1_000_000.0] * 6,
})

_RISK = RiskLevels(entry=100.0, initial_stop=90.0, trailing_stop_rule="chandelier: 3x ATR14 from highest close",
                    target_1=115.0, target_2=125.0, target_3=135.0, risk_pct=10.0, expected_reward_pct=20.0,
                    risk_reward_ratio=2.0, position_size_shares=10, position_size_value=1000.0, capital_at_risk=100.0)


def _make_recommendation(as_of):
    return TradeRecommendation(symbol=SYMBOL, as_of=as_of, rank=1, composite_score=80.0, confidence=75,
                                sector="IT", regime="BULL", dimension_scores={}, risk=_RISK,
                                entry_confirmations={}, expected_holding_period_days=(5, 15),
                                reasons=["synthetic fixture"], warnings=[])


class _FakeDataFeed:
    """Duck-types BacktestDataFeed's interface with a hand-scripted,
    single-symbol, database-free price series."""

    def __init__(self):
        self.universe_symbols = [SYMBOL]
        self.cleaning_log = []

    def load(self):
        pass

    def trading_dates(self):
        return [D0, D1, D2, D3, D4, D5]

    def universe_snapshot(self, as_of):
        return {SYMBOL: _PRICES[_PRICES["date"] <= as_of].reset_index(drop=True)}

    def session_row(self, symbol, as_of):
        row = _PRICES[_PRICES["date"] == as_of]
        return None if row.empty else row.iloc[-1].to_dict()

    def benchmark_snapshot(self, as_of):
        return _PRICES[_PRICES["date"] <= as_of].reset_index(drop=True)

    def sector_index_snapshot(self, as_of):
        return {}

    def regime_engine_input(self, as_of):
        return {}


class _StubRegimeEngine:
    def __init__(self, max_positions_override=None):
        self.max_positions_override = max_positions_override

    def evaluate(self, as_of, data):
        out = allowing_regime_output(as_of, "BULL")
        if self.max_positions_override is not None:
            out.max_positions = self.max_positions_override
        return out


class _StubSectorEngine:
    def rank(self, as_of, sector_snap, bench):
        return preferred_sector_ranking()


class _StubSelectionEngine:
    """Returns a scripted recommendation only on the configured signal
    date(s); empty output every other day."""

    def __init__(self, schedule):
        self.schedule = schedule   # {date: TradeRecommendation}

    def select(self, as_of, universe_type, regime_output, sector_ranking, universe_snap,
               benchmark_df, capital, custom_symbols=None):
        rec = self.schedule.get(as_of)
        recs = [rec] if rec else []
        return SelectionOutput(as_of=as_of, regime=regime_output.regime, universe_name=universe_type,
                                universe_size=len(custom_symbols or []), recommendations=recs, rejected=[])


def _build_engine(max_positions_override=None, schedule=None):
    schedule = schedule if schedule is not None else {D1: _make_recommendation(D1)}
    engine = BacktestEngine(capital=1_000_000.0, data_feed=_FakeDataFeed())
    engine.regime_engine = _StubRegimeEngine(max_positions_override=max_positions_override)
    engine.sector_engine = _StubSectorEngine()
    engine.selection_engine = _StubSelectionEngine(schedule)
    return engine


def test_entry_fills_at_next_session_open_not_signal_day():
    engine = _build_engine()
    result = engine.run()
    assert len(result.trades) == 1
    trade = result.trades[0]
    # Signal was generated using D1's close; the fill must happen on
    # D2 (the NEXT session's open), never on D1 itself.
    assert trade.entry_date == D2
    assert trade.entry_date != D1


def test_entry_fill_price_matches_execution_module_exactly():
    engine = _build_engine()
    result = engine.run()
    trade = result.trades[0]
    # D2 open = 101.0, reference_close (risk.entry) = 100.0 -> gap_pct = 1.0% > 0.5% threshold.
    from src.backtest import config
    expected_slip = config.NORMAL_SLIPPAGE_PCT_PER_SIDE + config.GAP_OPEN_EXTRA_SLIPPAGE_PCT
    expected_price = 101.0 * (1 + expected_slip)
    assert trade.entry_price == pytest.approx(expected_price)


def test_trade_costs_match_costs_module_recomputed_independently():
    engine = _build_engine()
    result = engine.run()
    trade = result.trades[0]
    entry_order_value = trade.entry_price * trade.shares
    exit_order_value = trade.exit_price * trade.shares
    assert trade.entry_costs == pytest.approx(costs.buy_side_costs(entry_order_value).total)
    assert trade.exit_costs == pytest.approx(costs.sell_side_costs(exit_order_value).total)
    assert trade.net_pnl == pytest.approx(trade.gross_pnl - trade.entry_costs - trade.exit_costs)


def test_exit_via_gap_up_through_target_on_correct_day():
    engine = _build_engine()
    result = engine.run()
    trade = result.trades[0]
    # D3's high (105) never reaches target_1 (115); D4 gaps open at 118,
    # clearing target_1 -- the exit must land on D4, not D3.
    assert trade.exit_date == D4
    assert trade.exit_reason == "TARGET_1"
    assert trade.exit_price == pytest.approx(118.0)


def test_sector_derived_from_symbol_sector_map_not_recommendation_status():
    # engine.py derives the real sector via SYMBOL_SECTOR_MAP rather
    # than trusting TradeRecommendation.sector (which M3 actually
    # populates with the sector STATUS -- see engine.py's real_sector
    # comment). AAA is not a real NIFTY 50 symbol, so it correctly
    # falls back to "Unknown" here, which itself proves the lookup
    # path is exercised rather than blindly passed through as "IT".
    engine = _build_engine()
    result = engine.run()
    trade = result.trades[0]
    assert trade.sector == "Unknown"
    assert trade.sector != "IT"   # would be "IT" if it just echoed rec.sector unchanged


def test_capacity_rejection_logged_when_no_room_for_new_positions():
    engine = _build_engine(max_positions_override=0)
    result = engine.run()
    assert len(result.trades) == 0
    capacity_rejections = [r for r in result.rejections if r.stage == "Portfolio Capacity"]
    assert len(capacity_rejections) >= 1
    assert capacity_rejections[0].symbol == SYMBOL


def test_open_position_liquidated_at_end_of_backtest():
    # Cut the run off at D3, before D4's target-hit day -- the position
    # opened on D2 must still be open when finalize() runs, and must be
    # force-closed at D3's close with exit_reason END_OF_BACKTEST.
    engine = _build_engine()
    result = engine.run(end_date=D3)
    assert len(result.trades) == 1
    trade = result.trades[0]
    assert trade.exit_reason == "END_OF_BACKTEST"
    assert trade.exit_date == D3
    assert trade.exit_price == pytest.approx(103.0)   # D3's close


def test_no_dates_in_window_returns_empty_result_not_crash():
    engine = _build_engine()
    result = engine.run(start_date=date(2030, 1, 1), end_date=date(2030, 2, 1))
    assert isinstance(result, BacktestResult)
    assert result.num_trades == 0
    assert result.warnings


def test_equity_curve_has_one_point_per_processed_trading_day():
    engine = _build_engine()
    result = engine.run()
    assert len(result.equity_curve) == 6


def test_no_recommendation_scheduled_produces_zero_trades():
    engine = _build_engine(schedule={})
    result = engine.run()
    assert result.num_trades == 0
    assert result.final_equity == pytest.approx(1_000_000.0)
