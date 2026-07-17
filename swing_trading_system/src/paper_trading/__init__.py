"""M4.9: Paper Trading Infrastructure.

A fully separate package. Nothing here modifies src/selection (Entry
Engine V1), src/entry_v2 (Entry Engine V2), src/regime, src/risk,
src/portfolio, or src/backtest -- every signal, regime, sector, risk,
and execution/cost decision is made by calling those modules'
existing, unmodified public functions/classes, exactly the same way
src/backtest/engine.py already does. What this package owns is new,
additive territory: persisting paper-trading state across separate
daily process invocations, tracking Maximum Adverse/Favorable
Excursion (MAE/MFE) on open virtual positions (which the backtest
Trade model does not capture, since a completed historical backtest
has no operational need for it), logging every recommendation either
engine produces (not just the ones that became trades), and producing
the daily comparison report.

See docs/paper_trading or the M4.9 completion report for the full
design rationale, including why this reuses BacktestDataFeed,
MarketRegimeEngine, SectorEngine, execution.py, and costs.py directly
rather than re-implementing any of them.
"""
