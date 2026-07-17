"""The M4 Backtest Engine.

This is the orchestrator that proves (or disproves) an edge -- and it
does so by calling the EXACT SAME signal-generation classes the live
system would use, unmodified:

    MarketRegimeEngine.evaluate()      (src/regime/engine.py, M2)
    SectorEngine.rank()                 (src/regime/sector_engine.py, M2)
    StockSelectionEngine.select()       (src/selection/engine.py, M3)

Nothing in this file re-implements a filter, a score, a stop, or a
target -- that would be exactly the "duplicated signal logic" M4's
mission explicitly forbids (and exactly the mistake the legacy
src/backtest/engine.py this file replaces made: it had its own
_find_setups/_enter heuristic and its own hardcoded
entry+2*risk/3*risk/5*risk target formula, wired to nothing this
project actually researched, tested, or approved in M2/M3).

What this file DOES own, because it is backtest/live-execution
territory, not signal-generation territory:
  * the day-by-day event loop and trading calendar
  * turning a recommendation into an actual fill (src/backtest/execution.py)
  * transaction costs (src/backtest/costs.py)
  * trade management once a position is open: the trailing (chandelier)
    stop ratchets daily using the stock's own ATR14, recomputed here
    because M3's Risk Engine only computes the *rule* once at
    selection time ("Chandelier exit: ... re-evaluated each session"),
    it does not run a multi-day position-management loop itself.

Scope decision on targets: only Target 1 and the trailing stop are
used as live exit triggers. Target 2 / Target 3 are recorded on every
Trade for reference, but M3's own documentation is explicit that the
50/30/20 target-exit weighting "is not an order-routing instruction" --
a real partial-exit implementation (scaling out at T2/T3) is left as
future scope (see Known Limitations), not fabricated here as more
sophisticated than it is.

Design note on process_day()/finalize(): the day-by-day loop is
exposed as a standalone step (process_day) rather than buried inside
run(), and all mutable state lives in self.state (a plain dict) rather
than local variables -- this is not incidental. A live daily job needs
exactly this shape (load yesterday's persisted state, process today,
persist state again) and this backtest engine is written so that
shape is already correct rather than something a future milestone has
to retrofit. It also lets a long historical run be processed in
resumable chunks (checkpointing self.state and self.regime_engine's
history between chunks), which is how this project's own M4 validation
run was actually executed end-to-end.

M4.6 addition: the Entry Engine used in Step F is now selectable via a
feature flag (see __init__'s entry_engine param and
src/backtest/config.py's ENTRY_ENGINE) -- "V1" (default,
src.selection.engine.StockSelectionEngine, unchanged) or "V2"
(src.entry_v2.engine.EntryEngineV2, the M4.5.5 design blueprint). This
is the ONLY change M4.6 made to this file; process_day(), finalize(),
run(), and every cost/execution/trade-management line below are
byte-for-byte the same as the M4 version, and "V1" mode reproduces the
exact pre-M4.6 behavior.
"""
from dataclasses import dataclass, field
from datetime import date
from typing import Dict, List, Optional

from src.backtest import config as bt_config
from src.backtest import costs
from src.backtest import execution
from src.backtest.data_feed import BacktestDataFeed
from src.backtest.models import BacktestResult, EquityPoint, RejectionEvent, Trade
from src.regime.engine import MarketRegimeEngine
from src.regime.sector_engine import SectorEngine
from src.selection import config as sel_config
from src.selection import indicators as sel_ind
from src.selection.engine import StockSelectionEngine
from src.utils.logger import get_logger

logger = get_logger("backtest_engine")


@dataclass
class _OpenPosition:
    symbol: str
    entry_date: date
    entry_price: float
    shares: int
    initial_stop: float
    effective_stop: float
    target_1: float
    target_2: float
    target_3: float
    planned_risk_reward: float
    sector: str
    regime_at_entry: str
    composite_score_at_entry: float
    confidence_at_entry: int
    capital_at_risk: float
    entry_costs: float
    entry_gap_pct: float
    partial_fill: bool
    dimension_scores_at_entry: Dict[str, float] = field(default_factory=dict)
    highest_close_since_entry: float = field(default=0.0)


class BacktestEngine:
    def __init__(self, capital: float = bt_config.DEFAULT_CAPITAL_RS,
                 universe_symbols: Optional[List[str]] = None,
                 data_feed: Optional[BacktestDataFeed] = None,
                 entry_engine: Optional[str] = None):
        # --- M4.6: Entry Engine selection (feature flag, additive only).
        # Everything else in this class, and every other line of this
        # file, is unchanged from M4 -- see src/backtest/config.py's
        # ENTRY_ENGINE docstring. Default ("V1", or entry_engine=None)
        # reproduces the exact pre-M4.6 behavior: StockSelectionEngine,
        # unchanged. "V2" swaps in the M4.5.5 design blueprint's
        # EntryEngineV2 (src/entry_v2/), a completely separate engine
        # -- imported lazily right here so that a "V1"-only run never
        # even imports the V2 package. ---
        self.entry_engine_version = (entry_engine or bt_config.ENTRY_ENGINE).upper()
        if self.entry_engine_version not in ("V1", "V2"):
            raise ValueError(
                f"BacktestEngine entry_engine must be 'V1' or 'V2' (got {self.entry_engine_version!r}); "
                f"'BOTH' is a comparison-layer concept (see src/backtest/comparison.py), not a single "
                f"engine instance's mode.")
        self.initial_capital = capital
        self.feed = data_feed or BacktestDataFeed(universe_symbols=universe_symbols)
        self.universe_symbols = self.feed.universe_symbols
        self.regime_engine = MarketRegimeEngine()
        self.sector_engine = SectorEngine()
        if self.entry_engine_version == "V2":
            from src.entry_v2.engine import EntryEngineV2
            self.selection_engine = EntryEngineV2()
        else:
            self.selection_engine = StockSelectionEngine()
        self.state = self._fresh_state()

    def _fresh_state(self) -> Dict:
        return {
            "cash": self.initial_capital,
            "open_positions": {},          # symbol -> _OpenPosition
            "pending_entries": [],
            "trades": [],
            "equity_curve": [],
            "rejections": [],
            "missed_entries": [],
            "warnings": [],
        }

    # -----------------------------------------------------------------
    # Convenience one-shot entry point (fine for short windows; for a
    # long historical run this project processed dates in resumable
    # chunks via repeated process_day() calls -- see docs/M4 design doc).
    # -----------------------------------------------------------------
    def run(self, start_date: Optional[date] = None, end_date: Optional[date] = None) -> BacktestResult:
        self.feed.load()
        dates = self.feed.trading_dates()
        if start_date:
            dates = [d for d in dates if d >= start_date]
        if end_date:
            dates = [d for d in dates if d <= end_date]
        if not dates:
            return BacktestResult(start_date=start_date, end_date=end_date,
                                   initial_capital=self.initial_capital, final_equity=self.initial_capital,
                                   warnings=["No trading dates in the requested window"])
        for as_of in dates:
            self.process_day(as_of)
        return self.finalize(dates)

    # -----------------------------------------------------------------
    # One trading session. Mutates self.state in place. This is the
    # ENTIRE live-trading-equivalent daily routine: resolve yesterday's
    # queued entries, manage open positions, mark to market, run the
    # Regime -> Sector -> Selection pipeline, queue new entries.
    # -----------------------------------------------------------------
    def process_day(self, as_of: date) -> None:
        s = self.state
        universe_snap = self.feed.universe_snapshot(as_of)

        # --- Step A: resolve yesterday's recommendations at today's open. ---
        for pend in s["pending_entries"]:
            row = self.feed.session_row(pend["symbol"], as_of)
            if row is None:
                s["missed_entries"].append({"date": as_of, "symbol": pend["symbol"],
                                             "reason": "No session data for this symbol today"})
                continue
            fill = execution.simulate_entry(row, reference_close=pend["reference_close"],
                                             planned_shares=pend["planned_shares"])
            if not fill.filled:
                s["missed_entries"].append({"date": as_of, "symbol": pend["symbol"], "reason": fill.missed_reason})
                continue
            order_value = fill.filled_price * fill.filled_shares
            entry_cost = costs.buy_side_costs(order_value).total
            if entry_cost + order_value > s["cash"]:
                s["missed_entries"].append({"date": as_of, "symbol": pend["symbol"],
                                             "reason": "Insufficient cash at fill time"})
                continue
            s["cash"] -= (order_value + entry_cost)
            risk = pend["risk"]
            # NOTE: M3's TradeRecommendation.sector actually holds the
            # Sector Engine STATUS ("PREFERRED"/"NEUTRAL"/"AVOIDED"),
            # not the sector's name -- see src/selection/engine.py's
            # `sector=cand["sector_status"] or "Unknown"`. That's a
            # harmless label mix-up for M3's own purposes (it never
            # groups by sector name itself), but M4's failure analysis
            # explicitly needs the real sector name ("worst sectors"),
            # so it's looked up here from the same SYMBOL_SECTOR_MAP
            # M3 itself uses -- no change to any M3 selection/scoring/
            # risk logic, just a correct label for reporting.
            real_sector = sel_config.SYMBOL_SECTOR_MAP.get(pend["symbol"], "Unknown")
            s["open_positions"][pend["symbol"]] = _OpenPosition(
                symbol=pend["symbol"], entry_date=as_of, entry_price=fill.filled_price,
                shares=fill.filled_shares, initial_stop=risk.initial_stop, effective_stop=risk.initial_stop,
                target_1=risk.target_1, target_2=risk.target_2, target_3=risk.target_3,
                planned_risk_reward=risk.risk_reward_ratio, sector=real_sector,
                regime_at_entry=pend["regime"], composite_score_at_entry=pend["composite_score"],
                confidence_at_entry=pend["confidence"], capital_at_risk=risk.capital_at_risk,
                entry_costs=entry_cost, entry_gap_pct=fill.gap_pct, partial_fill=fill.partial_fill,
                dimension_scores_at_entry=pend.get("dimension_scores", {}),
                highest_close_since_entry=fill.filled_price,
            )
        s["pending_entries"] = []

        # --- Step B: manage open positions (trailing stop + exit check). ---
        for sym in list(s["open_positions"].keys()):
            pos = s["open_positions"][sym]
            row = self.feed.session_row(sym, as_of)
            if row is None:
                continue
            close = float(row["close"])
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
                s["cash"] += (order_value - exit_cost)
                gross_pnl = (exit_fill.filled_price - pos.entry_price) * pos.shares
                net_pnl = gross_pnl - pos.entry_costs - exit_cost
                allocation = pos.entry_price * pos.shares
                s["trades"].append(Trade(
                    symbol=sym, entry_date=pos.entry_date, entry_price=pos.entry_price,
                    exit_date=as_of, exit_price=exit_fill.filled_price, shares=pos.shares,
                    exit_reason=exit_fill.reason, stop_loss_initial=pos.initial_stop,
                    target_1=pos.target_1, target_2=pos.target_2, target_3=pos.target_3,
                    planned_risk_reward=pos.planned_risk_reward, gross_pnl=gross_pnl,
                    entry_costs=pos.entry_costs, exit_costs=exit_cost, net_pnl=net_pnl,
                    net_pnl_pct_of_allocation=(net_pnl / allocation * 100) if allocation else 0.0,
                    holding_days=(as_of - pos.entry_date).days, sector=pos.sector,
                    regime_at_entry=pos.regime_at_entry, composite_score_at_entry=pos.composite_score_at_entry,
                    confidence_at_entry=pos.confidence_at_entry, capital_at_risk=pos.capital_at_risk,
                    partial_fill=pos.partial_fill, entry_gap_pct=pos.entry_gap_pct,
                    dimension_scores_at_entry=pos.dimension_scores_at_entry,
                ))
                del s["open_positions"][sym]

        # --- Step C: mark-to-market equity for today. ---
        positions_value = 0.0
        for sym, pos in s["open_positions"].items():
            hist = universe_snap.get(sym)
            if hist is not None and not hist.empty:
                positions_value += pos.shares * float(hist["close"].iloc[-1])
            else:
                positions_value += pos.shares * pos.entry_price

        # --- Step D: Regime Engine (master controller, called once per
        # day, sequential -- self.regime_engine keeps its own history). ---
        regime_input = self.feed.regime_engine_input(as_of)
        regime_output = self.regime_engine.evaluate(as_of, regime_input)

        equity = s["cash"] + positions_value
        s["equity_curve"].append(EquityPoint(as_of=as_of, equity=equity, cash=s["cash"],
                                              positions_value=positions_value,
                                              open_positions=len(s["open_positions"]), regime=regime_output.regime))

        # --- Step E: Sector Engine. ---
        sector_ranking = self.sector_engine.rank(as_of, self.feed.sector_index_snapshot(as_of),
                                                  self.feed.benchmark_snapshot(as_of))

        # --- Step F: Stock Selection Engine -- run every day regardless
        # of capacity, so rejection-reason statistics (failure analysis)
        # reflect the pipeline's true daily behavior, not just the days
        # we had room to act. self.selection_engine is either V1
        # (StockSelectionEngine) or V2 (EntryEngineV2) per __init__'s
        # entry_engine_version -- identical call site either way, both
        # implement the same .select(...) contract. ---
        capacity = max(0, regime_output.max_positions - len(s["open_positions"]))
        eligible_symbols = [sym for sym in self.universe_symbols if sym not in s["open_positions"]]
        sel_out = self.selection_engine.select(
            as_of, "CUSTOM", regime_output, sector_ranking, universe_snap,
            self.feed.benchmark_snapshot(as_of), capital=equity, custom_symbols=eligible_symbols,
        )
        for r in sel_out.rejected:
            s["rejections"].append(RejectionEvent(as_of=as_of, symbol=r.symbol, stage=r.stage, reason=r.reason))

        for idx, rec in enumerate(sel_out.recommendations):
            if idx >= capacity:
                s["rejections"].append(RejectionEvent(as_of=as_of, symbol=rec.symbol, stage="Portfolio Capacity",
                                                        reason="Portfolio at capacity"))
                continue
            reference_close = rec.risk.entry
            planned_shares = rec.risk.position_size_shares
            cash_affordable = int(s["cash"] // (reference_close * 1.02)) if reference_close > 0 else 0
            planned_shares = min(planned_shares, cash_affordable)
            if planned_shares <= 0:
                s["missed_entries"].append({"date": as_of, "symbol": rec.symbol,
                                             "reason": "Insufficient cash to size any shares"})
                continue
            s["pending_entries"].append({
                "symbol": rec.symbol, "planned_shares": planned_shares, "reference_close": reference_close,
                "risk": rec.risk, "sector": rec.sector, "regime": rec.regime,
                "composite_score": rec.composite_score, "confidence": rec.confidence,
                "dimension_scores": {name: ds.score for name, ds in rec.dimension_scores.items()},
            })

    # -----------------------------------------------------------------
    # Liquidate remaining open positions and build the final result.
    # `dates` must be the full, ordered list of sessions process_day()
    # was called on (used only for start/end and the benchmark curve).
    # -----------------------------------------------------------------
    def finalize(self, dates: List[date]) -> BacktestResult:
        s = self.state
        last_date = dates[-1]
        last_snap = self.feed.universe_snapshot(last_date)
        for sym, pos in list(s["open_positions"].items()):
            hist = last_snap.get(sym)
            exit_price = float(hist["close"].iloc[-1]) if hist is not None and not hist.empty else pos.entry_price
            order_value = exit_price * pos.shares
            exit_cost = costs.sell_side_costs(order_value).total
            s["cash"] += (order_value - exit_cost)
            gross_pnl = (exit_price - pos.entry_price) * pos.shares
            net_pnl = gross_pnl - pos.entry_costs - exit_cost
            allocation = pos.entry_price * pos.shares
            s["trades"].append(Trade(
                symbol=sym, entry_date=pos.entry_date, entry_price=pos.entry_price,
                exit_date=last_date, exit_price=exit_price, shares=pos.shares,
                exit_reason="END_OF_BACKTEST", stop_loss_initial=pos.initial_stop,
                target_1=pos.target_1, target_2=pos.target_2, target_3=pos.target_3,
                planned_risk_reward=pos.planned_risk_reward, gross_pnl=gross_pnl,
                entry_costs=pos.entry_costs, exit_costs=exit_cost, net_pnl=net_pnl,
                net_pnl_pct_of_allocation=(net_pnl / allocation * 100) if allocation else 0.0,
                holding_days=(last_date - pos.entry_date).days, sector=pos.sector,
                regime_at_entry=pos.regime_at_entry, composite_score_at_entry=pos.composite_score_at_entry,
                confidence_at_entry=pos.confidence_at_entry, capital_at_risk=pos.capital_at_risk,
                partial_fill=pos.partial_fill, entry_gap_pct=pos.entry_gap_pct,
                dimension_scores_at_entry=pos.dimension_scores_at_entry,
            ))
        s["open_positions"] = {}
        if s["equity_curve"]:
            s["equity_curve"][-1] = EquityPoint(as_of=last_date, equity=s["cash"], cash=s["cash"],
                                                 positions_value=0.0, open_positions=0,
                                                 regime=s["equity_curve"][-1].regime)

        benchmark_curve = self._benchmark_equity_curve(dates)

        return BacktestResult(
            start_date=dates[0], end_date=dates[-1], initial_capital=self.initial_capital,
            final_equity=s["cash"], trades=s["trades"], equity_curve=s["equity_curve"],
            rejections=s["rejections"], missed_entries=s["missed_entries"],
            warnings=s["warnings"] + self.feed.cleaning_log, benchmark_equity_curve=benchmark_curve,
        )

    def _benchmark_equity_curve(self, dates: List[date]) -> List[EquityPoint]:
        """Buy-and-hold the equal-weight NIFTY 50 constituent proxy
        from the first to the last backtest date, for the Benchmark
        Comparison metric."""
        proxy = self.feed.benchmark_snapshot(dates[-1])
        if proxy.empty:
            return []
        first_close = float(proxy["close"].iloc[0])
        if first_close <= 0:
            return []
        units = self.initial_capital / first_close
        curve = []
        proxy_by_date = {row["date"]: row["close"] for row in proxy.to_dict("records")}
        last_known = first_close
        for d in dates:
            if d in proxy_by_date:
                last_known = proxy_by_date[d]
            curve.append(EquityPoint(as_of=d, equity=units * last_known, cash=0.0,
                                      positions_value=units * last_known, open_positions=0, regime=""))
        return curve
