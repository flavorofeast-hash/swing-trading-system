"""EntryEngineV2: the M4.6 orchestrator for Entry Engine V2, implementing
docs/M4.5.5_Entry_Model_v2_Design_Blueprint.docx exactly as designed.
A completely separate engine from src.selection.engine.StockSelectionEngine
("Entry Engine V1") -- V1 is untouched by this file and by every other
file in this package. Selected via the ENTRY_ENGINE feature flag
(src.backtest.config.ENTRY_ENGINE), configuration only; no code edits
are required to switch between V1 and V2.

Produces the identical SelectionOutput / TradeRecommendation contract
V1 produces (both imported directly from src.selection.models, never
duplicated), so every downstream consumer -- Risk Engine, Portfolio
Engine, Backtest Engine, Telegram Reporting -- requires zero code
changes to consume V2's output, per the design blueprint's Section
11.4 compatibility constraint.

Reused UNCHANGED from V1 (all explicitly Approved / production-stable
per the M4.6 mandate, not part of this redesign):
  * Market Regime Engine (consumed via regime_output, passed in by the caller)
  * Sector Engine (consumed via sector_ranking, passed in by the caller)
  * Risk Engine (src.selection.risk.compute_risk_levels)
  * Regime / Sector / Liquidity / Trend / Risk-Assessment filter gates (src.selection.filters)
  * UniverseBuilder (src.selection.universe)
  * sector_strength_score / risk_reward_score / breakout_quality_score /
    momentum_score (src.selection.scoring) -- reused as raw calculations;
    only breakout_quality's and momentum's ROLE changes (design blueprint Section 10)

New in V2 (this package): Compression Score, Volume Dry-Up/Expansion,
Relative Strength Acceleration, Support Retest / Base Formation /
Higher-Low-High structure, the Confirmation Engine, and the Confidence
Engine -- see design blueprint Sections 4-9.

IMPLEMENTATION NOTE on the Trend gate (see the M4.6 completion report's
Known Limitations for the full explanation): the design blueprint's
Section 11.3 decision-flow template lists a universal Trend gate before
pathway selection, but its own per-model descriptions are more specific
-- Section 3.1 (Pullback) says it "reuses the Trend filter and Regime
dimension as-is for the trend-context gate"; Section 3.2 (Compression
Breakout) never mentions requiring it. A compressed, pre-move stock is,
by construction, unlikely to already show ADX >= 20 (V1's trend-strength
floor) -- applying that gate universally would make the Compression
pathway almost unreachable, defeating the "detect before the crowd"
objective this entire redesign exists to serve. This implementation
therefore applies src.selection.filters.trend_filter as a gate on the
Pullback pathway only (matching Section 3.1's explicit compatibility
note), and does not require it for the Compression pathway. This is a
judgment call made during implementation, not a silent deviation --
flagged here and in the completion report for explicit review.

IMPLEMENTATION NOTE on compression's exclude_last=True: see
src.entry_v2.compression.compute_compression's own docstring. The
session a coil actually resolves on is, by construction, a wide/high-
volume session; without exclude_last=True, that same session would
immediately (and trivially) un-classify itself as "compressed" on the
exact day Volume Expansion wants to treat it as the trigger. This was
caught during this implementation's own test development (not present
in the design blueprint's prose, which does not go to this level of
mechanical detail) and is called out here and in the completion report.
"""
from datetime import date
from typing import Dict, List, Optional
import pandas as pd

from src.regime.models import RegimeOutput, DimensionScore
from src.regime.sector_engine import SectorRanking
from src.entry_v2 import config as v2_config
from src.entry_v2 import compression as v2_compression
from src.entry_v2 import volume_signals as v2_volume
from src.entry_v2 import rs_redesign as v2_rs
from src.entry_v2 import confirmation as v2_confirm
from src.entry_v2 import confidence_model as v2_confidence
from src.entry_v2 import scoring as v2_scoring
from src.selection import config as sel_config
from src.selection import filters as sel_filters
from src.selection import risk as risk_engine
from src.selection import scoring as sel_scoring
from src.selection.models import TradeRecommendation, RejectedStock, SelectionOutput
from src.selection.universe import UniverseBuilder


def _sector_status_for(symbol: str, sector_ranking: SectorRanking) -> Optional[str]:
    sector_name = sel_config.SYMBOL_SECTOR_MAP.get(symbol)
    if sector_name is None:
        return None
    for r in sector_ranking.ranks:
        if r.sector == sector_name:
            return r.status
    return None


def _sector_rank_for(symbol: str, sector_ranking: SectorRanking):
    sector_name = sel_config.SYMBOL_SECTOR_MAP.get(symbol)
    if sector_name is None:
        return None, None, None
    for r in sector_ranking.ranks:
        if r.sector == sector_name:
            return r.status, r.rank, len(sector_ranking.ranks)
    return None, None, None


class EntryEngineV2:
    """Entry Engine V2. Same .select(...) signature and return type as
    src.selection.engine.StockSelectionEngine ("Entry Engine V1") --
    see that class's docstring for the interface contract this
    mirrors."""
    ENGINE_VERSION = "V2"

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

        # --- Stage 1: Market Regime Approval (unchanged gate, reused). ---
        stage1_pass, stage1_reason, stage1_detail = sel_filters.regime_approval(
            regime_output.allow_new_buys, regime_output.capital_preservation, regime_output.regime)
        if not stage1_pass:
            for symbol in universe.included:
                rejected.append(RejectedStock(symbol, "Stage 1: Market Regime Approval", stage1_reason, stage1_detail))
            return SelectionOutput(as_of=as_of, regime=regime_output.regime, universe_name=universe_name,
                                    universe_size=len(universe.included), recommendations=[],
                                    rejected=rejected, warnings=warnings)

        max_position_value = None
        if regime_output.max_positions > 0:
            max_position_value = (capital * (regime_output.max_exposure_pct / 100)
                                   * regime_output.position_size_multiplier
                                   / regime_output.max_positions)

        # --- Relative Strength Acceleration needs a cross-sectional
        # rank of the WHOLE universe, computed once per as_of rather
        # than per candidate (design blueprint Section 6). ---
        current_rs_ranks = v2_rs.rank_universe_by_relative_strength(stock_data, benchmark_df, as_of)
        past_rs_ranks = v2_rs.rank_universe_by_relative_strength(
            stock_data, benchmark_df, as_of, sessions_back=v2_config.RS_RANK_DERIVATIVE_LOOKBACK_DAYS)

        survivors = []
        for symbol in universe.included:
            df = stock_data[symbol]
            sector_status = _sector_status_for(symbol, sector_ranking)

            ok, reason, detail = sel_filters.sector_approval(sector_status, sector_ranking.available)
            if not ok:
                rejected.append(RejectedStock(symbol, "Stage 2: Sector Approval (unchanged, reused)", reason, detail))
                continue

            ok, reason, detail = sel_filters.liquidity_filter(df, as_of)
            if not ok:
                rejected.append(RejectedStock(symbol, "Stage 3: Liquidity (filter-only, Section 8)", reason, detail))
                continue

            trend_ok, trend_reason, trend_detail = sel_filters.trend_filter(df, as_of)

            # exclude_last=True: the session a coil actually resolves on
            # is, by construction, a wide/high-volume session -- this
            # measures "how coiled was the setup heading into today's
            # trigger", not "is today's now-expanding candle itself
            # still quiet" (see compute_compression's docstring; same
            # exclude_last idiom V1 already uses for breakout levels).
            comp = v2_compression.compute_compression(df, as_of, exclude_last=True)
            vol_sig = v2_volume.compute_volume_signals(df, as_of)
            pullback_ok, retracement_pct, pullback_detail = v2_confirm.pullback_eligible(df, as_of)

            # --- Pathway selection (design blueprint Section 11.3, Step
            # 4): the Compression pathway if genuinely compressed; else
            # the Pullback pathway, which requires the Trend gate (see
            # module docstring); otherwise, no setup today. ---
            if comp.available and comp.is_compressed:
                pathway = "compression"
            elif trend_ok and pullback_ok:
                pathway = "pullback"
            else:
                reason_bits = []
                if not (comp.available and comp.is_compressed):
                    reason_bits.append("not compressed")
                if not trend_ok:
                    reason_bits.append(f"trend gate (Pullback pathway): {trend_reason or 'fail'}")
                elif not pullback_ok:
                    reason_bits.append(f"no shallow pullback ({pullback_detail})")
                rejected.append(RejectedStock(symbol, "Stage 4: Pathway Selection", "No Setup",
                                               "; ".join(reason_bits) or "No compression or pullback setup"))
                continue

            bq_score = sel_scoring.breakout_quality_score(df, as_of)
            mo_score = sel_scoring.momentum_score(df, as_of)
            dim_lookup = {"breakout_quality": bq_score, "momentum": mo_score}

            if pathway == "compression":
                conf_result = v2_confirm.evaluate_compression_pathway(df, as_of, vol_sig, comp, dim_lookup)
            else:
                conf_result = v2_confirm.evaluate_pullback_pathway(df, as_of, dim_lookup)

            if not conf_result.passed:
                rejected.append(RejectedStock(symbol, "Entry Confirmation", "Weak Setup", conf_result.reason))
                continue

            risk = risk_engine.compute_risk_levels(df, as_of, capital, regime_output.position_size_multiplier,
                                                     max_position_value)
            if risk is None:
                rejected.append(RejectedStock(symbol, "Stage 9: Risk Assessment (unchanged, reused)", "Poor Risk Reward",
                                               "Could not compute a sane stop/target from available data"))
                continue
            ok, reason, detail = sel_filters.risk_assessment_filter(risk.risk_reward_ratio, risk.risk_pct)
            if not ok:
                rejected.append(RejectedStock(symbol, "Stage 9: Risk Assessment (unchanged, reused)", reason, detail))
                continue

            survivors.append({"symbol": symbol, "df": df, "risk": risk, "sector_status": sector_status,
                               "pathway": pathway, "compression": comp, "volume_signals": vol_sig,
                               "confirmation": conf_result, "breakout_quality": bq_score, "momentum": mo_score})

        scored = []
        for cand in survivors:
            symbol, risk, sector_status = cand["symbol"], cand["risk"], cand["sector_status"]
            _, sector_rank, sector_total = _sector_rank_for(symbol, sector_ranking)
            rs_accel = v2_rs.compute_rs_acceleration(symbol, current_rs_ranks, past_rs_ranks)

            scores = {
                "compression": DimensionScore("compression", cand["compression"].score, None,
                                               available=cand["compression"].available, detail=cand["compression"].detail),
                "rs_acceleration": DimensionScore("rs_acceleration", rs_accel.score, rs_accel.rank_derivative,
                                                   available=rs_accel.available, detail=rs_accel.detail),
                "confirmation_quality": DimensionScore("confirmation_quality",
                                                        cand["confirmation"].confirmation_quality_score, None,
                                                        detail=cand["confirmation"].reason),
                "sector_strength": sel_scoring.sector_strength_score(sector_status, sector_rank, sector_total),
                "risk_reward": sel_scoring.risk_reward_score(risk.risk_reward_ratio),
            }
            composite, missing = v2_scoring.composite_score_v2(scores)
            if composite < v2_config.MIN_COMPOSITE_SCORE_TO_RANK_V2:
                rejected.append(RejectedStock(symbol, "Stage 10: Ranking", "Below Quality Bar",
                                               f"Composite score {composite:.1f} below the "
                                               f"{v2_config.MIN_COMPOSITE_SCORE_TO_RANK_V2} bar"))
                continue
            scored.append({**cand, "scores": scores, "composite": composite, "missing": missing})

        scored.sort(key=lambda c: c["composite"], reverse=True)

        recommendations: List[TradeRecommendation] = []
        for cand in scored:
            if len(recommendations) >= v2_config.MAX_DAILY_RECOMMENDATIONS_V2:
                rejected.append(RejectedStock(cand["symbol"], "Stage 10: Ranking", "Below Quality Bar",
                                               f"Ranked #{len(recommendations) + 1}+ but the daily cap is "
                                               f"{v2_config.MAX_DAILY_RECOMMENDATIONS_V2} (reused from V1)"))
                continue
            symbol, risk, scores = cand["symbol"], cand["risk"], cand["scores"]
            confidence = v2_confidence.compute_confidence(
                scores["compression"].score, scores["rs_acceleration"].score,
                scores["confirmation_quality"].score, missing_dimension_count=len(cand["missing"]))
            reasons = self._build_reasons(cand)
            recommendations.append(TradeRecommendation(
                symbol=symbol, as_of=as_of, rank=len(recommendations) + 1,
                composite_score=cand["composite"], confidence=confidence,
                sector=cand["sector_status"] or "Unknown", regime=regime_output.regime,
                dimension_scores=scores, risk=risk,
                entry_confirmations=cand["confirmation"].confirmations,
                expected_holding_period_days=v2_config.EXPECTED_HOLDING_PERIOD_DAYS_V2,
                reasons=reasons,
                warnings=[f"{name}: {scores[name].detail}" for name in cand["missing"]],
            ))

        return SelectionOutput(as_of=as_of, regime=regime_output.regime, universe_name=universe_name,
                                universe_size=len(universe.included), recommendations=recommendations,
                                rejected=rejected, warnings=warnings)

    def _build_reasons(self, cand: Dict) -> List[str]:
        pathway = cand["pathway"]
        comp, vol_sig, conf = cand["compression"], cand["volume_signals"], cand["confirmation"]
        risk, scores = cand["risk"], cand["scores"]
        reasons = [
            f"Why selected ({pathway} pathway): {comp.detail}",
            f"Why now: {vol_sig.detail}; {conf.reason}",
            f"Why this sector: {scores['sector_strength'].detail}",
            f"Why this risk: stop placed at {risk.initial_stop:.2f} ({risk.risk_pct:.1f}% of entry) "
            f"-- Risk Engine, unchanged from V1",
            f"Why this target: R:R {risk.risk_reward_ratio:.2f}",
            f"Why this stop: {risk.trailing_stop_rule}",
            f"Relative strength: {scores['rs_acceleration'].detail}",
        ]
        return reasons
