"""StockSelectionEngine: the M3 orchestrator. Runs the full 10-stage
pipeline, obeys the Regime Engine as master controller, and produces a
small, ranked list of TradeRecommendations plus a fully explainable
rejection list.

Used identically by live trading and backtesting -- select() is a pure
function of (as_of, regime_output, sector_ranking, stock_data,
benchmark_df, capital); it does not know or care whether it is being
called from a live daily job or a backtest loop, satisfying the
platform-wide "one signal-generation implementation" rule.
"""
from datetime import date
from typing import Dict, List, Optional
import pandas as pd

from src.regime.models import RegimeOutput
from src.regime.sector_engine import SectorRanking
from src.selection import config
from src.selection import filters
from src.selection import scoring
from src.selection import entry as entry_engine
from src.selection import risk as risk_engine
from src.selection.models import TradeRecommendation, RejectedStock, SelectionOutput
from src.selection.universe import UniverseBuilder


def _sector_status_for(symbol: str, sector_ranking: SectorRanking) -> Optional[str]:
    sector_name = config.SYMBOL_SECTOR_MAP.get(symbol)
    if sector_name is None:
        return None
    for r in sector_ranking.ranks:
        if r.sector == sector_name:
            return r.status
    return None


def _sector_rank_for(symbol: str, sector_ranking: SectorRanking):
    sector_name = config.SYMBOL_SECTOR_MAP.get(symbol)
    if sector_name is None:
        return None, None, None
    for r in sector_ranking.ranks:
        if r.sector == sector_name:
            return r.status, r.rank, len(sector_ranking.ranks)
    return None, None, None


class StockSelectionEngine:
    def select(self, as_of: date, universe_name: str, regime_output: RegimeOutput,
               sector_ranking: SectorRanking, stock_data: Dict[str, pd.DataFrame],
               benchmark_df: pd.DataFrame, capital: float,
               custom_symbols: Optional[List[str]] = None) -> SelectionOutput:
        rejected: List[RejectedStock] = []
        warnings: List[str] = []

        universe = UniverseBuilder().build(universe_name, as_of, stock_data, custom_symbols)
        warnings.extend(universe.warnings)
        for symbol, reason in universe.excluded.items():
            rejected.append(RejectedStock(symbol, "Universe", "Insufficient Data / Excluded", reason))

        # --- Stage 1: Market Regime Approval (checked once, applies to
        # every candidate -- the Regime Engine is the master controller). ---
        stage1_pass, stage1_reason, stage1_detail = filters.regime_approval(
            regime_output.allow_new_buys, regime_output.capital_preservation, regime_output.regime)
        if not stage1_pass:
            for symbol in universe.included:
                rejected.append(RejectedStock(symbol, "Stage 1: Market Regime Approval", stage1_reason, stage1_detail))
            return SelectionOutput(as_of=as_of, regime=regime_output.regime, universe_name=universe_name,
                                    universe_size=len(universe.included), recommendations=[],
                                    rejected=rejected, warnings=warnings)

        # --- Per-stock stages 2-9, in order, short-circuiting on the
        # first failure ("only stocks surviving every stage proceed"). ---
        survivors: List[Dict] = []
        # Per-position value cap. Must incorporate position_size_multiplier,
        # not just max_exposure_pct/max_positions: those two alone are not
        # guaranteed monotonic with a regime's overall caution (e.g.
        # HIGH_VOLATILITY's 40%/4 positions = 10%/position actually exceeds
        # BULL's 75%/10 positions = 7.5%/position, even though
        # HIGH_VOLATILITY is the more defensive regime). Folding the
        # multiplier in keeps the cap consistent with the regime's own
        # risk dial instead of accidentally working against it.
        max_position_value = None
        if regime_output.max_positions > 0:
            max_position_value = (capital * (regime_output.max_exposure_pct / 100)
                                   * regime_output.position_size_multiplier
                                   / regime_output.max_positions)

        for symbol in universe.included:
            df = stock_data[symbol]
            sector_status = _sector_status_for(symbol, sector_ranking)

            ok, reason, detail = filters.sector_approval(sector_status, sector_ranking.available)
            if not ok:
                rejected.append(RejectedStock(symbol, "Stage 2: Sector Approval", reason, detail))
                continue

            ok, reason, detail = filters.liquidity_filter(df, as_of)
            if not ok:
                rejected.append(RejectedStock(symbol, "Stage 3: Liquidity", reason, detail))
                continue

            ok, reason, detail = filters.trend_filter(df, as_of)
            if not ok:
                rejected.append(RejectedStock(symbol, "Stage 4: Trend", reason, detail))
                continue

            ok, reason, detail = filters.momentum_filter(df, as_of)
            if not ok:
                rejected.append(RejectedStock(symbol, "Stage 5: Momentum", reason, detail))
                continue

            ok, reason, detail = filters.volume_confirmation_filter(df, as_of)
            if not ok:
                rejected.append(RejectedStock(symbol, "Stage 6: Volume Confirmation", reason, detail))
                continue

            ok, reason, detail = filters.relative_strength_filter(df, benchmark_df, as_of)
            if not ok:
                rejected.append(RejectedStock(symbol, "Stage 7: Relative Strength", reason, detail))
                continue

            ok, reason, detail = filters.volatility_filter(df, as_of)
            if not ok:
                rejected.append(RejectedStock(symbol, "Stage 8: Volatility", reason, detail))
                continue

            risk = risk_engine.compute_risk_levels(df, as_of, capital, regime_output.position_size_multiplier,
                                                    max_position_value)
            if risk is None:
                rejected.append(RejectedStock(symbol, "Stage 9: Risk Assessment", "Poor Risk Reward",
                                               "Could not compute a sane stop/target from available data"))
                continue

            ok, reason, detail = filters.risk_assessment_filter(risk.risk_reward_ratio, risk.risk_pct)
            if not ok:
                rejected.append(RejectedStock(symbol, "Stage 9: Risk Assessment", reason, detail))
                continue

            survivors.append({"symbol": symbol, "df": df, "risk": risk, "sector_status": sector_status})

        # --- Stage 10: Scoring + Ranking ---
        scored = []
        for cand in survivors:
            symbol, df, risk, sector_status = cand["symbol"], cand["df"], cand["risk"], cand["sector_status"]
            _, sector_rank, sector_total = _sector_rank_for(symbol, sector_ranking)
            scores = {
                "trend": scoring.trend_score(df, as_of),
                "momentum": scoring.momentum_score(df, as_of),
                "volume": scoring.volume_score(df, as_of),
                "relative_strength": scoring.relative_strength_score(df, benchmark_df, as_of),
                "sector_strength": scoring.sector_strength_score(sector_status, sector_rank, sector_total),
                "breakout_quality": scoring.breakout_quality_score(df, as_of),
                "volatility": scoring.volatility_score(df, as_of),
                "liquidity": scoring.liquidity_score(df, as_of),
                "risk_reward": scoring.risk_reward_score(risk.risk_reward_ratio),
            }
            composite, missing = scoring.composite_score(scores)
            if composite < config.MIN_COMPOSITE_SCORE_TO_RANK:
                rejected.append(RejectedStock(symbol, "Stage 10: Ranking", "Below Quality Bar",
                                               f"Composite score {composite:.1f} below the {config.MIN_COMPOSITE_SCORE_TO_RANK} bar"))
                continue
            scored.append({"symbol": symbol, "df": df, "risk": risk, "scores": scores,
                            "composite": composite, "missing": missing, "sector_status": sector_status})

        scored.sort(key=lambda c: c["composite"], reverse=True)

        # --- Entry Confirmation Engine: final gate on the ranked list,
        # stops once MAX_DAILY_RECOMMENDATIONS have been confirmed. ---
        recommendations: List[TradeRecommendation] = []
        for cand in scored:
            if len(recommendations) >= config.MAX_DAILY_RECOMMENDATIONS:
                rejected.append(RejectedStock(cand["symbol"], "Stage 10: Ranking", "Below Quality Bar",
                                               f"Ranked #{len(recommendations) + 1}+ but the daily cap is "
                                               f"{config.MAX_DAILY_RECOMMENDATIONS} (quality over quantity)"))
                continue

            symbol, df, risk = cand["symbol"], cand["df"], cand["risk"]
            entry_result = entry_engine.evaluate(df, benchmark_df, as_of, cand["sector_status"],
                                                  sector_ranking.available, regime_output.allow_new_buys)
            if not entry_result.passed:
                rejected.append(RejectedStock(symbol, "Entry Confirmation", "Weak Trend", entry_result.reason))
                continue

            confidence = self._confidence(cand["composite"], len(cand["missing"]), entry_result.confirmations)
            reasons = self._build_reasons(cand["scores"], risk, cand["sector_status"])
            recommendations.append(TradeRecommendation(
                symbol=symbol, as_of=as_of, rank=len(recommendations) + 1,
                composite_score=cand["composite"], confidence=confidence,
                sector=cand["sector_status"] or "Unknown", regime=regime_output.regime,
                dimension_scores=cand["scores"], risk=risk,
                entry_confirmations=entry_result.confirmations,
                expected_holding_period_days=config.EXPECTED_HOLDING_PERIOD_DAYS,
                reasons=reasons,
                warnings=[f"{name}: {cand['scores'][name].detail}" for name in cand["missing"]],
            ))

        return SelectionOutput(as_of=as_of, regime=regime_output.regime, universe_name=universe_name,
                                universe_size=len(universe.included), recommendations=recommendations,
                                rejected=rejected, warnings=warnings)

    def _confidence(self, composite_score: float, missing_count: int, confirmations: Dict[str, bool]) -> int:
        span = 100 - config.MIN_COMPOSITE_SCORE_TO_RANK
        base = 50 + 50 * min(max((composite_score - config.MIN_COMPOSITE_SCORE_TO_RANK) / span, 0), 1) if span > 0 else 50
        conf = base
        conf *= (config.SCORE_MISSING_DIMENSION_PENALTY ** missing_count)
        failed_confirmations = sum(1 for v in confirmations.values() if not v)
        conf *= (config.ENTRY_CONFIRMATION_PENALTY_PER_MISS ** failed_confirmations)
        return int(max(config.CONFIDENCE_FLOOR, min(config.CONFIDENCE_CEILING, round(conf))))

    def _build_reasons(self, scores, risk, sector_status) -> List[str]:
        reasons = []
        reasons.append(f"Why selected: trend={scores['trend'].detail}; momentum={scores['momentum'].detail}")
        reasons.append(f"Why now: {scores['breakout_quality'].detail}; {scores['volume'].detail}")
        reasons.append(f"Why this sector: sector status is {sector_status or 'Unknown'} ({scores['sector_strength'].detail})")
        reasons.append(f"Why this risk: stop placed at {risk.initial_stop:.2f} ({risk.risk_pct:.1f}% of entry) -- "
                        f"the tighter of a structural swing-low and an ATR-based volatility cap")
        reasons.append(f"Why this target: targets derived from rolling structural highs (20/60/252-session), "
                        f"independent of the stop distance -- R:R {risk.risk_reward_ratio:.2f} is a genuine output")
        reasons.append(f"Why this stop: {risk.trailing_stop_rule}")
        return reasons
