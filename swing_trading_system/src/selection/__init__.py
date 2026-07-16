"""Stock Selection Engine (Phase 3, M3).

Selects a small number of exceptionally high-quality swing-trade
candidates from a configurable stock universe. Obeys the Market Regime
Engine (src/regime/) as the master controller -- no recommendation may
be produced if the regime forbids new buys or has capital preservation
active. Optimizes for quality and capital preservation, not for trade
frequency: "no trade" is a normal, expected daily outcome.
"""
