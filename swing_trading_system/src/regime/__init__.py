"""Market Regime Engine (Phase 3, M2) -- the master controller.

Per the approved M2 mission: no BUY or SELL recommendation may bypass
this engine. Everything here is a pure function of data available as
of the evaluation date -- no module in this package imports future
data, and no module here imports src.screeners, src.risk, or
src.execution (regime -> strategy is a one-way dependency, enforced by
not importing in that direction; see M2 completion report).
"""
