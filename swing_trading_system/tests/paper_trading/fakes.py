"""Shared fake data feed / stub engines for paper trading tests --
same duck-typing pattern as tests/backtest/test_engine.py's
_FakeDataFeed, so paper trading's orchestration is tested the same way
the backtest engine's already is: a hand-scripted, database-free price
series with every expected value computable by hand.
"""
from datetime import date

import pandas as pd

from src.selection.models import RiskLevels, SelectionOutput, TradeRecommendation
from tests.selection.scenario_helpers import allowing_regime_output, preferred_sector_ranking

SYMBOL = "AAA"
_DATES = pd.bdate_range("2024-01-01", periods=8)
D0, D1, D2, D3, D4, D5, D6, D7 = [d.date() for d in _DATES]

# D0: baseline. D1: signal day. D2: entry fill (next open). D3: quiet.
# D4: gaps up through target_1 -> WIN close. D5-D7: a second symbol-run
# window for a stop-loss scenario, if a test wants it.
PRICES = pd.DataFrame({
    "date": [D0, D1, D2, D3, D4, D5, D6, D7],
    "open": [100.0, 100.0, 101.0, 102.0, 118.0, 119.0, 119.0, 119.0],
    "high": [101.0, 101.0, 102.0, 105.0, 120.0, 120.0, 119.5, 119.5],
    "low": [99.0, 99.0, 100.5, 100.0, 117.0, 118.5, 118.5, 118.5],
    "close": [100.0, 100.0, 101.5, 103.0, 119.0, 119.5, 119.0, 119.0],
    "volume": [1_000_000.0] * 8,
})

RISK = RiskLevels(entry=100.0, initial_stop=90.0, trailing_stop_rule="chandelier: 3x ATR14 from highest close",
                   target_1=115.0, target_2=125.0, target_3=135.0, risk_pct=10.0, expected_reward_pct=20.0,
                   risk_reward_ratio=2.0, position_size_shares=10, position_size_value=1000.0, capital_at_risk=100.0)


def make_recommendation(as_of, symbol=SYMBOL, rank=1):
    return TradeRecommendation(symbol=symbol, as_of=as_of, rank=rank, composite_score=80.0, confidence=75,
                                sector="IT", regime="BULL", dimension_scores={}, risk=RISK,
                                entry_confirmations={}, expected_holding_period_days=(5, 15),
                                reasons=["synthetic fixture"], warnings=[])


class FakeDataFeed:
    def __init__(self, symbols=(SYMBOL,), prices=PRICES, dates=None):
        self.universe_symbols = list(symbols)
        self.cleaning_log = []
        self._prices = prices
        self._dates = dates or [D0, D1, D2, D3, D4, D5, D6, D7]

    def load(self):
        pass

    def trading_dates(self):
        return self._dates

    def universe_snapshot(self, as_of):
        return {s: self._prices[self._prices["date"] <= as_of].reset_index(drop=True) for s in self.universe_symbols}

    def session_row(self, symbol, as_of):
        row = self._prices[self._prices["date"] == as_of]
        return None if row.empty else row.iloc[-1].to_dict()

    def benchmark_snapshot(self, as_of):
        return self._prices[self._prices["date"] <= as_of].reset_index(drop=True)

    def sector_index_snapshot(self, as_of):
        return {}

    def regime_engine_input(self, as_of):
        return {}


class StubRegimeEngine:
    def __init__(self, max_positions_override=None):
        self.max_positions_override = max_positions_override
        self.history = []

    def evaluate(self, as_of, data):
        out = allowing_regime_output(as_of, "BULL")
        if self.max_positions_override is not None:
            out.max_positions = self.max_positions_override
        self.history.append(out)
        return out


class StubSectorEngine:
    def rank(self, as_of, sector_snap, bench):
        return preferred_sector_ranking()


class StubSelectionEngine:
    """Returns a scripted list of recommendations only on the
    configured signal date(s); empty output every other day."""

    def __init__(self, schedule):
        self.schedule = schedule   # {date: [TradeRecommendation, ...]}

    def select(self, as_of, universe_type, regime_output, sector_ranking, universe_snap,
               benchmark_df, capital, custom_symbols=None):
        recs = self.schedule.get(as_of, [])
        return SelectionOutput(as_of=as_of, regime=regime_output.regime, universe_name=universe_type,
                                universe_size=len(custom_symbols or []), recommendations=recs, rejected=[])
