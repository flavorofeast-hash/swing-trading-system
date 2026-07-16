import sys
from pathlib import Path
sys.path.insert(0, str(Path(__file__).parent))
from src.data.data_ingestion import DataIngestion
from src.screeners.master_screener import MasterScreener

screener = MasterScreener()
ingestion = DataIngestion()

print("=" * 70)
print("DIAGNOSTIC")
print("=" * 70)

for sym in ["RELIANCE", "TCS", "INFY", "HDFCBANK", "SBIN"]:
    print("\n--- " + sym + " ---")
    df = screener.load_stock_data(sym)
    if df.empty:
        print("  NO DATA")
        continue
    print("  Rows: " + str(len(df)))
    if len(df) < 200:
        print("  INSUFFICIENT")
        continue
    df = screener.tech_calc.calculate_all(df)
    latest = df.iloc[-1]
    trend = screener._score_trend(df, latest)
    momentum = screener._score_momentum(df, latest)
    volume = screener._score_volume(df, latest)
    breakout = screener._score_breakout(df, latest)
    master = trend + momentum + volume + breakout
    entry, stop, targets = screener._calculate_levels(df, latest)
    risk = entry - stop
    rr = (targets[0] - entry) / risk if risk > 0 else 0
    print("  Trend: " + str(trend) + " Mom: " + str(momentum) + " Vol: " + str(volume) + " Break: " + str(breakout))
    print("  MASTER: " + str(master) + " R:R: " + str(round(rr, 2)))
