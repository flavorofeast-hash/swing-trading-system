"""Sector Engine (Phase 3, M2) -- ranks sector indices by relative
strength against the NIFTY 50 benchmark, so the (future, M3) stock
selection engine can require a stock's sector to be in the top half of
this ranking before it's eligible for a new-entry recommendation.

Kept independent of src/regime/engine.py (no import of
MarketRegimeEngine here, and MarketRegimeEngine does not import this
module either) -- the two are combined by a caller (e.g. the future
daily pipeline), not by one depending on the other, per the M2 rule
against circular dependencies.
"""
from dataclasses import dataclass, field
from datetime import date
from typing import Dict, List
import pandas as pd

from src.regime.indicators import slice_to_as_of, compute_ema

MIN_SECTORS_FOR_RANKING = 3

# Weights for the multi-window relative-strength blend: more weight on
# the medium window (63d) for stability, but recent (21d) and longer
# (126d) windows both contribute so a single sharp week doesn't flip a
# sector's rank on its own.
RS_WINDOW_WEIGHTS = {21: 0.35, 63: 0.40, 126: 0.25}


@dataclass
class SectorRank:
    sector: str
    rs_score: float          # blended relative strength vs benchmark, can be +/-
    momentum_21d_pct: float
    in_uptrend: bool         # close > EMA50 on the sector index itself
    rank: int                # 1 = strongest
    status: str              # PREFERRED / NEUTRAL / AVOIDED


@dataclass
class SectorRanking:
    as_of: date
    available: bool
    ranks: List[SectorRank] = field(default_factory=list)
    breadth_pct_uptrend: float = 0.0
    warnings: List[str] = field(default_factory=list)

    def preferred_sectors(self) -> List[str]:
        return [r.sector for r in self.ranks if r.status == "PREFERRED"]

    def avoided_sectors(self) -> List[str]:
        return [r.sector for r in self.ranks if r.status == "AVOIDED"]

    def rank_of(self, sector: str) -> int:
        for r in self.ranks:
            if r.sector == sector:
                return r.rank
        return len(self.ranks) + 1  # unranked sectors are treated as worst


class SectorEngine:
    def rank(self, as_of: date, sector_index_dfs: Dict[str, pd.DataFrame],
              benchmark_df: pd.DataFrame) -> SectorRanking:
        bench = slice_to_as_of(benchmark_df, as_of)
        max_window = max(RS_WINDOW_WEIGHTS)
        if len(bench) < max_window + 1:
            return SectorRanking(as_of, available=False,
                                  warnings=[f"Benchmark has only {len(bench)} rows, need {max_window + 1}"])

        entries = []
        skipped = []
        for sector_name, df in sector_index_dfs.items():
            sdf = slice_to_as_of(df, as_of)
            if len(sdf) < max_window + 1:
                skipped.append(f"{sector_name}: insufficient history ({len(sdf)} rows)")
                continue
            rs_score = self._blended_rs(sdf, bench)
            ema50 = compute_ema(sdf["close"], 50)
            in_uptrend = bool(sdf["close"].iloc[-1] > ema50.iloc[-1])
            momentum_21d = float((sdf["close"].iloc[-1] / sdf["close"].iloc[-22] - 1) * 100)
            entries.append((sector_name, rs_score, momentum_21d, in_uptrend))

        if len(entries) < MIN_SECTORS_FOR_RANKING:
            return SectorRanking(as_of, available=False,
                                  warnings=[f"Only {len(entries)} sector(s) with sufficient data "
                                            f"(need {MIN_SECTORS_FOR_RANKING}); ranking withheld rather than "
                                            f"produced on too small a sample"] + skipped)

        entries.sort(key=lambda e: e[1], reverse=True)
        n = len(entries)
        preferred_cutoff = max(1, -(-n // 2))          # top half, rounded up
        avoided_cutoff = max(1, n // 4)                 # bottom quarter, rounded down (min 1)

        ranks = []
        for i, (sector_name, rs_score, momentum_21d, in_uptrend) in enumerate(entries, start=1):
            if i <= preferred_cutoff:
                status = "PREFERRED"
            elif i > n - avoided_cutoff:
                status = "AVOIDED"
            else:
                status = "NEUTRAL"
            ranks.append(SectorRank(sector_name, rs_score, momentum_21d, in_uptrend, i, status))

        breadth = 100 * sum(1 for r in ranks if r.in_uptrend) / len(ranks)
        return SectorRanking(as_of, available=True, ranks=ranks, breadth_pct_uptrend=breadth, warnings=skipped)

    def _blended_rs(self, sector_df: pd.DataFrame, bench_df: pd.DataFrame) -> float:
        total = 0.0
        for window, weight in RS_WINDOW_WEIGHTS.items():
            sector_roc = (sector_df["close"].iloc[-1] / sector_df["close"].iloc[-(window + 1)] - 1) * 100
            bench_roc = (bench_df["close"].iloc[-1] / bench_df["close"].iloc[-(window + 1)] - 1) * 100
            total += weight * (sector_roc - bench_roc)
        return float(total)
