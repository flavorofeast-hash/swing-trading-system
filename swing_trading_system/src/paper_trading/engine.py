"""The Paper Trading Engine: one instance runs ONE entry engine's
(V1 or V2) virtual portfolio forward, one calendar day at a time,
across separate process invocations.

Every signal-generation decision is made by calling the existing,
unmodified public API: MarketRegimeEngine.evaluate(), SectorEngine.rank(),
and StockSelectionEngine.select() / EntryEngineV2.select() -- the exact
same three call sites src/backtest/engine.py already uses, for the
same reason that file's own docstring gives: nothing here re-implements
a filter, a score, a stop, or a target. Execution realism (fills,
slippage, gap handling) and transaction costs are likewise the
existing, unmodified src/backtest/execution.py and src/backtest/costs.py
-- paper trading uses the identical fill/cost model as the M4.7/M4.8
backtest so results stay methodologically comparable, not a friendlier
"paper trading is easy mode" approximation.

What is new here (see module docstring in models.py for the full list):
recommendation logging (every candidate the engine surfaces, not just
the ones that became trades), MAE/MFE tracking on open positions, and
day-by-day state persistence designed for repeated, separate process
invocations rather than one long-running loop.

Regime-engine warm-up: MarketRegimeEngine is stateful (self.history
accumulates across evaluate() calls; recovery/confirmation logic reads
back into it). Rather than serialize that internal history to disk,
this engine replays evaluate()/rank() over every trading date strictly
before the day being processed, once per fresh process (~10ms/day,
~5s for the full available history) -- simpler and more robust than a
second serialization surface, and self-healing across restarts by
construction. The virtual PORTFOLIO (cash/positions/trades), by
contrast, is never replay-derived from the historical backtest: a
fresh PortfolioState starts empty at whatever date paper trading is
first run, precisely because M4.9's mandate is to collect NEW,
independent evidence, not to re-import the M4.7/M4.8 backtest's
already-analyzed trades.
"""
from dataclasses import replace
from datetime import date
from pathlib import Path
from typing import Dict, List, Optional

from src.backtest import costs, execution
from src.backtest.data_feed import BacktestDataFeed
from src.paper_trading import config as pt_config
from src.paper_trading import serialization
from src.paper_trading.models import (
    PaperEquityPoint, PortfolioState, RecommendationRecord, VirtualPosition, VirtualTrade,
)
from src.regime.engine import MarketRegimeEngine
from src.regime.sector_engine import SectorEngine
from src.selection import config as sel_config
from src.selection import indicators as sel_ind
from src.selection.engine import StockSelectionEngine
from src.utils.logger import get_logger

logger = get_logger("paper_trading_engine")


class PaperTradingEngine:
    def __init__(self, engine_version: str, state_dir: Optional[Path] = None,
                 capital: float = pt_config.PAPER_TRADING_CAPITAL_RS,
                 universe_symbols: Optional[List[str]] = None,
                 data_feed: Optional[BacktestDataFeed] = None):
        if engine_version not in pt_config.ENGINES:
            raise ValueError(f"engine_version must be one of {pt_config.ENGINES}, got {engine_version!r}")
        self.engine_version = engine_version
        self.capital = capital
        self.state_dir = Path(state_dir or pt_config.DEFAULT_STATE_DIR) / engine_version

        self.feed = data_feed or BacktestDataFeed(universe_symbols=universe_symbols)
        self.feed.load()
        self.universe_symbols = self.feed.universe_symbols

        self.regime_engine = MarketRegimeEngine()
        self.sector_engine = SectorEngine()
        if engine_version == "V2":
            from src.entry_v2.engine import EntryEngineV2
            self.selection_engine = EntryEngineV2()
        else:
            self.selection_engine = StockSelectionEngine()

        self._paths = {
            "portfolio": self.state_dir / pt_config.PORTFOLIO_STATE_FILENAME,
            "recs": self.state_dir / pt_config.RECOMMENDATIONS_LOG_FILENAME,
            "trades": self.state_dir / pt_config.TRADES_LOG_FILENAME,
        }
        loaded = serialization.load_portfolio_state(self._paths["portfolio"])
        self.state: PortfolioState = loaded or PortfolioState(engine=engine_version, cash=capital)

        self._regime_warmed_through: Optional[date] = None  # in-memory only, see module docstring

    # -----------------------------------------------------------------
    def _warm_up_regime_history(self, as_of: date) -> None:
        all_dates = self.feed.trading_dates()
        pending = [d for d in all_dates if d < as_of]
        if self._regime_warmed_through is not None:
            pending = [d for d in pending if d > self._regime_warmed_through]
        for d in pending:
            self.regime_engine.evaluate(d, self.feed.regime_engine_input(d))
        # sector_engine is stateless -- nothing to warm up there.

    # -----------------------------------------------------------------
    def process_day(self, as_of: date) -> None:
        """One paper-trading session. Idempotent: calling this again
        for a date already in self.state.processed_dates is a no-op,
        so a scheduled job can safely re-invoke it without double-
        booking a position."""
        if as_of.isoformat() in self.state.processed_dates:
            logger.info(f"{self.engine_version}: {as_of} already processed, skipping")
            return

        self._warm_up_regime_history(as_of)
        s = self.state
        universe_snap = self.feed.universe_snapshot(as_of)

        existing_recs = serialization.load_all_recommendations(self._paths["recs"])
        recs_by_id = {r.rec_id: r for r in existing_recs}
        new_trades: List[VirtualTrade] = []
        changed_rec_ids = set()

        # --- Step A: resolve yesterday's queued recommendations at today's open. ---
        for pend in s.pending_entries:
            rec_id = pend["rec_id"]
            row = self.feed.session_row(pend["symbol"], as_of)
            if row is None:
                if rec_id in recs_by_id:
                    recs_by_id[rec_id].status = "MISSED_FILL"
                    changed_rec_ids.add(rec_id)
                continue
            fill = execution.simulate_entry(row, reference_close=pend["reference_close"],
                                             planned_shares=pend["planned_shares"])
            if not fill.filled:
                if rec_id in recs_by_id:
                    recs_by_id[rec_id].status = "MISSED_FILL"
                    changed_rec_ids.add(rec_id)
                continue
            order_value = fill.filled_price * fill.filled_shares
            entry_cost = costs.buy_side_costs(order_value).total
            if entry_cost + order_value > s.cash:
                if rec_id in recs_by_id:
                    recs_by_id[rec_id].status = "REJECTED_CASH"
                    changed_rec_ids.add(rec_id)
                continue
            s.cash -= (order_value + entry_cost)
            risk = pend["risk"]
            real_sector = sel_config.SYMBOL_SECTOR_MAP.get(pend["symbol"], "Unknown")
            s.open_positions[pend["symbol"]] = VirtualPosition(
                rec_id=rec_id, engine=self.engine_version, symbol=pend["symbol"], entry_date=as_of,
                entry_price=fill.filled_price, shares=fill.filled_shares,
                initial_stop=risk["initial_stop"], effective_stop=risk["initial_stop"],
                target_1=risk["target_1"], target_2=risk["target_2"], target_3=risk["target_3"],
                planned_risk_reward=risk["risk_reward_ratio"], sector=real_sector,
                regime_at_entry=pend["regime"], composite_score_at_entry=pend["composite_score"],
                confidence_at_entry=pend["confidence"], capital_at_risk=risk["capital_at_risk"],
                entry_costs=entry_cost, entry_gap_pct=fill.gap_pct, partial_fill=fill.partial_fill,
                dimension_scores_at_entry=pend.get("dimension_scores", {}),
                highest_close_since_entry=fill.filled_price,
                lowest_low_since_entry=fill.filled_price, highest_high_since_entry=fill.filled_price,
            )
            if rec_id in recs_by_id:
                recs_by_id[rec_id].status = "OPENED"
                changed_rec_ids.add(rec_id)
        s.pending_entries = []

        # --- Step B: manage open positions (MAE/MFE, trailing stop, exit check). ---
        for sym in list(s.open_positions.keys()):
            pos = s.open_positions[sym]
            row = self.feed.session_row(sym, as_of)
            if row is None:
                continue
            low, high, close = float(row["low"]), float(row["high"]), float(row["close"])
            pos.lowest_low_since_entry = min(pos.lowest_low_since_entry, low)
            pos.highest_high_since_entry = max(pos.highest_high_since_entry, high)
            if close > pos.highest_close_since_entry:
                pos.highest_close_since_entry = close

            hist = universe_snap.get(sym)
            if hist is not None and len(hist) >= sel_config.ATR_PERIOD + 1:
                atr = float(sel_ind.compute_atr(hist, sel_config.ATR_PERIOD).iloc[-1])
                chandelier = pos.highest_close_since_entry - sel_config.TRAILING_STOP_ATR_MULTIPLIER * atr
                pos.effective_stop = max(pos.effective_stop, chandelier, pos.initial_stop)

            exit_fill = execution.simulate_exit(row, stop_level=pos.effective_stop,
                                                 targets={"TARGET_1": pos.target_1})
            if exit_fill.filled:
                order_value = exit_fill.filled_price * pos.shares
                exit_cost = costs.sell_side_costs(order_value).total
                s.cash += (order_value - exit_cost)
                gross_pnl = (exit_fill.filled_price - pos.entry_price) * pos.shares
                net_pnl = gross_pnl - pos.entry_costs - exit_cost
                allocation = pos.entry_price * pos.shares
                mae_pct = (pos.lowest_low_since_entry - pos.entry_price) / pos.entry_price * 100
                mfe_pct = (pos.highest_high_since_entry - pos.entry_price) / pos.entry_price * 100
                holding_days = (as_of - pos.entry_date).days
                trade = VirtualTrade(
                    rec_id=pos.rec_id, engine=self.engine_version, symbol=sym, entry_date=pos.entry_date,
                    entry_price=pos.entry_price, exit_date=as_of, exit_price=exit_fill.filled_price,
                    shares=pos.shares, exit_reason=exit_fill.reason, stop_loss_initial=pos.initial_stop,
                    target_1=pos.target_1, target_2=pos.target_2, target_3=pos.target_3,
                    planned_risk_reward=pos.planned_risk_reward, gross_pnl=gross_pnl,
                    entry_costs=pos.entry_costs, exit_costs=exit_cost, net_pnl=net_pnl,
                    net_pnl_pct_of_allocation=(net_pnl / allocation * 100) if allocation else 0.0,
                    holding_days=holding_days, sector=pos.sector, regime_at_entry=pos.regime_at_entry,
                    composite_score_at_entry=pos.composite_score_at_entry,
                    confidence_at_entry=pos.confidence_at_entry, capital_at_risk=pos.capital_at_risk,
                    partial_fill=pos.partial_fill, entry_gap_pct=pos.entry_gap_pct,
                    mae_pct=mae_pct, mfe_pct=mfe_pct,
                    dimension_scores_at_entry=pos.dimension_scores_at_entry,
                )
                new_trades.append(trade)
                if pos.rec_id in recs_by_id:
                    r = recs_by_id[pos.rec_id]
                    r.status = "CLOSED"
                    r.outcome = "WIN" if net_pnl > 0 else "LOSS"
                    r.mae_pct = mae_pct
                    r.mfe_pct = mfe_pct
                    r.holding_days = holding_days
                    r.exit_reason = exit_fill.reason
                    r.exit_date = as_of
                    r.exit_price = exit_fill.filled_price
                    r.net_pnl = net_pnl
                    changed_rec_ids.add(pos.rec_id)
                del s.open_positions[sym]

        # --- Step C: mark-to-market equity for today. ---
        positions_value = 0.0
        for sym, pos in s.open_positions.items():
            hist = universe_snap.get(sym)
            if hist is not None and not hist.empty:
                positions_value += pos.shares * float(hist["close"].iloc[-1])
            else:
                positions_value += pos.shares * pos.entry_price

        # --- Step D: Regime Engine (real call for as_of, not warm-up). ---
        regime_output = self.regime_engine.evaluate(as_of, self.feed.regime_engine_input(as_of))
        self._regime_warmed_through = as_of

        equity = s.cash + positions_value
        s.equity_curve.append(PaperEquityPoint(as_of=as_of, equity=equity, cash=s.cash,
                                                positions_value=positions_value,
                                                open_positions=len(s.open_positions), regime=regime_output.regime))

        # --- Step E: Sector Engine. ---
        sector_ranking = self.sector_engine.rank(as_of, self.feed.sector_index_snapshot(as_of),
                                                  self.feed.benchmark_snapshot(as_of))

        # --- Step F: Entry Engine (V1 or V2, per self.selection_engine) --
        # identical call site either way, both implement .select(...). ---
        capacity = max(0, regime_output.max_positions - len(s.open_positions))
        eligible_symbols = [sym for sym in self.universe_symbols if sym not in s.open_positions]
        sel_out = self.selection_engine.select(
            as_of, "CUSTOM", regime_output, sector_ranking, universe_snap,
            self.feed.benchmark_snapshot(as_of), capital=equity, custom_symbols=eligible_symbols,
        )

        new_recs: List[RecommendationRecord] = []
        for idx, rec in enumerate(sel_out.recommendations):
            rec_id = f"{self.engine_version}:{rec.symbol}:{as_of.isoformat()}"
            real_sector = sel_config.SYMBOL_SECTOR_MAP.get(rec.symbol, "Unknown")
            record = RecommendationRecord(
                rec_id=rec_id, date=as_of, engine=self.engine_version, symbol=rec.symbol,
                regime=rec.regime, sector=real_sector, entry=rec.risk.entry, stop=rec.risk.initial_stop,
                target_1=rec.risk.target_1, target_2=rec.risk.target_2, target_3=rec.risk.target_3,
                confidence=rec.confidence, risk_reward=rec.risk.risk_reward_ratio,
                capital_at_risk=rec.risk.capital_at_risk,
                expected_holding_period_days=tuple(rec.expected_holding_period_days),
                composite_score=rec.composite_score, rank=rec.rank, status="PENDING_FILL",
            )
            if idx >= capacity:
                record.status = "REJECTED_CAPACITY"
                new_recs.append(record)
                continue
            reference_close = rec.risk.entry
            planned_shares = rec.risk.position_size_shares
            cash_affordable = int(s.cash // (reference_close * 1.02)) if reference_close > 0 else 0
            planned_shares = min(planned_shares, cash_affordable)
            if planned_shares <= 0:
                record.status = "REJECTED_CASH"
                new_recs.append(record)
                continue
            new_recs.append(record)
            s.pending_entries.append({
                "rec_id": rec_id, "symbol": rec.symbol, "planned_shares": planned_shares,
                "reference_close": reference_close,
                "risk": {"initial_stop": rec.risk.initial_stop, "target_1": rec.risk.target_1,
                         "target_2": rec.risk.target_2, "target_3": rec.risk.target_3,
                         "risk_reward_ratio": rec.risk.risk_reward_ratio,
                         "capital_at_risk": rec.risk.capital_at_risk},
                "sector": rec.sector, "regime": rec.regime, "composite_score": rec.composite_score,
                "confidence": rec.confidence,
                "dimension_scores": {name: ds.score for name, ds in rec.dimension_scores.items()},
            })

        s.processed_dates.append(as_of.isoformat())

        # --- persist ---
        serialization.append_recommendations(new_recs, self._paths["recs"])
        if changed_rec_ids:
            updated_all = list(recs_by_id.values())
            serialization.rewrite_recommendations(updated_all, self._paths["recs"])
        if new_trades:
            serialization.append_trades(new_trades, self._paths["trades"])
        serialization.save_portfolio_state(s, self._paths["portfolio"])

    # -----------------------------------------------------------------
    def run_replay_demo(self, start_date: date, end_date: date) -> None:
        """Convenience wrapper for validation only: processes every
        trading date in [start_date, end_date] against ALREADY-KNOWN
        historical data. This is a functional demonstration that the
        pipeline works end to end -- it is explicitly NOT new,
        independent evidence (the same days were already consumed by
        the M4.7/M4.8 backtest), and must never be represented as such
        in any report."""
        dates = [d for d in self.feed.trading_dates() if start_date <= d <= end_date]
        for d in dates:
            self.process_day(d)

    def load_trades(self) -> List[VirtualTrade]:
        return serialization.load_all_trades(self._paths["trades"])

    def load_recommendations(self) -> List[RecommendationRecord]:
        return serialization.load_all_recommendations(self._paths["recs"])
