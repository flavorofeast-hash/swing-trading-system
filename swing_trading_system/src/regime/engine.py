"""The Market Regime Engine -- master controller (Phase 3, M2).

Usage:
    engine = MarketRegimeEngine()
    output = engine.evaluate(as_of, data)   # call once per session, in
                                             # chronological order
    output.regime, output.allow_new_buys, output.max_exposure_pct, ...

`data` is a dict of DataFrames, each already covering history up to
and including `as_of` (never beyond it -- see data_feed.py, which is
the only module responsible for enforcing that against the database).
Calling evaluate() out of chronological order, or with data containing
rows after `as_of`, will produce a nonsensical hysteresis history --
this class assumes sequential, look-ahead-free use, matching the
Phase 3 design and M2's explicit look-ahead-bias prohibition.
"""
from datetime import date, timedelta
from typing import Dict, List
import pandas as pd

from src.regime import config
from src.regime import indicators as ind
from src.regime.models import DimensionScore, RegimeOutput
from src.utils.logger import get_logger

logger = get_logger("market_regime_engine")


def _band_for_score(score: float):
    for name, lo, hi in config.SCORE_BANDS:
        if lo <= score <= hi or (name == config.SCORE_BANDS[0][0] and score > hi):
            return name, lo, hi
    return config.SCORE_BANDS[-1]  # fallback, should not happen given bands span 0-100


class MarketRegimeEngine:
    def __init__(self):
        self.history: List[RegimeOutput] = []

    # -----------------------------------------------------------------
    # Public entry point
    # -----------------------------------------------------------------
    def evaluate(self, as_of: date, data: Dict[str, pd.DataFrame]) -> RegimeOutput:
        nifty_df = data.get("nifty", pd.DataFrame())
        banknifty_df = data.get("banknifty", pd.DataFrame())
        vix_df = data.get("vix", pd.DataFrame())
        breadth_df = data.get("breadth", pd.DataFrame())
        ad_df = data.get("advance_decline", pd.DataFrame())
        nhnl_df = data.get("new_high_low", pd.DataFrame())
        vb_df = data.get("volume_breadth", pd.DataFrame())

        scores: Dict[str, DimensionScore] = {
            "nifty_trend": ind.trend_score(nifty_df, as_of, "NIFTY"),
            "banknifty_trend": ind.trend_score(banknifty_df, as_of, "BANKNIFTY"),
            "vix": ind.vix_score(vix_df, as_of),
            "breadth": ind.breadth_score(breadth_df, as_of),
            "advance_decline": ind.advance_decline_score(ad_df, as_of),
            "new_high_low": ind.new_high_low_score(nhnl_df, as_of),
            "volume_breadth": ind.volume_breadth_score(vb_df, as_of),
            "momentum": ind.momentum_score(nifty_df, as_of),
        }

        composite_score, missing = self._composite_score(scores)
        warnings = [f"{name}: {scores[name].detail}" for name in missing]

        raw_label, reasons = self._classify_raw(as_of, composite_score, scores, nifty_df, ad_df)
        official_label = self._apply_hysteresis(raw_label)

        confidence = self._confidence(composite_score, official_label, scores, len(missing))
        rules = config.REGIME_RULES[official_label]

        if official_label != raw_label:
            reasons.append(f"Hysteresis: raw signal is {raw_label}, but official regime holds at "
                            f"{official_label} until it is confirmed for {config.CONFIRMATION_DAYS} sessions")

        output = RegimeOutput(
            as_of=as_of, regime=official_label, raw_regime=raw_label,
            composite_score=composite_score, confidence=confidence,
            trading_bias=rules["trading_bias"], max_exposure_pct=rules["max_exposure_pct"],
            position_size_multiplier=rules["position_size_multiplier"], max_positions=rules["max_positions"],
            allow_new_buys=rules["allow_new_buys"], capital_preservation=rules["capital_preservation"],
            reasons=reasons, dimension_scores=scores, warnings=warnings,
        )
        self.history.append(output)
        return output

    # -----------------------------------------------------------------
    # Composite score
    # -----------------------------------------------------------------
    def _composite_score(self, scores: Dict[str, DimensionScore]):
        missing = [name for name, s in scores.items() if not s.available]
        available_weight = sum(w for name, w in config.DIMENSION_WEIGHTS.items()
                                if name in scores and scores[name].available)
        if available_weight <= 0:
            return 50.0, missing  # total data outage -- neutral, heavily penalized via confidence
        total = 0.0
        for name, weight in config.DIMENSION_WEIGHTS.items():
            if name not in scores or not scores[name].available or weight == 0:
                continue
            total += scores[name].score * (weight / available_weight)
        return float(total), missing

    # -----------------------------------------------------------------
    # Raw classification (precedence chain -- see module docstring and
    # config.py comments for why each rule exists and in this order)
    # -----------------------------------------------------------------
    def _classify_raw(self, as_of, composite_score, scores, nifty_df, ad_df):
        reasons = []

        # 1. PANIC -- immediate, overrides everything.
        vix_raw = scores["vix"].raw_value
        single_day = ind.single_day_change_pct(nifty_df, as_of)
        adv, dec = self._advance_decline_counts(ad_df, as_of)
        pct_advancing = 100 * adv / (adv + dec) if (adv is not None and dec is not None and (adv + dec) > 0) else None

        if vix_raw is not None and vix_raw > config.PANIC_VIX_THRESHOLD:
            reasons.append(f"PANIC: India VIX {vix_raw:.1f} above crisis threshold {config.PANIC_VIX_THRESHOLD}")
            return "PANIC", reasons
        if single_day is not None and single_day <= config.PANIC_SINGLE_DAY_DECLINE_PCT:
            reasons.append(f"PANIC: NIFTY single-day decline {single_day:.1f}% breaches {config.PANIC_SINGLE_DAY_DECLINE_PCT}%")
            return "PANIC", reasons
        if pct_advancing is not None and pct_advancing < config.PANIC_BREADTH_COLLAPSE_PCT:
            reasons.append(f"PANIC: only {pct_advancing:.1f}% of stocks advancing (breadth collapse)")
            return "PANIC", reasons

        band_name, lo, hi = _band_for_score(composite_score)
        reasons.append(f"Composite score {composite_score:.1f}/100 -> base band {band_name} [{lo}-{hi}]")

        # 2. RECOVERY -- recent Strong Bear/Panic, score climbed back out.
        if band_name != "STRONG_BULL" and self._recent_official_regime_in(("STRONG_BEAR", "PANIC")):
            if composite_score >= config.RECOVERY_MIN_SCORE:
                reasons.append(f"RECOVERY: Strong Bear/Panic within last {config.RECOVERY_LOOKBACK_DAYS} sessions, "
                                f"score has climbed back to {composite_score:.1f}")
                return "RECOVERY", reasons

        # 3. DISTRIBUTION -- only from an otherwise-bullish band.
        if band_name in ("STRONG_BULL", "BULL"):
            dist_days = ind.distribution_day_count(nifty_df, as_of, config.DISTRIBUTION_DAY_WINDOW)
            breadth_dropped = self._dimension_changed_by("breadth", scores, -config.DISTRIBUTION_BREADTH_DROP_POINTS,
                                                          config.DISTRIBUTION_BREADTH_DROP_WINDOW)
            if dist_days >= config.DISTRIBUTION_DAY_MIN_COUNT and breadth_dropped:
                reasons.append(f"DISTRIBUTION: {dist_days} distribution days in last "
                                f"{config.DISTRIBUTION_DAY_WINDOW} sessions with deteriorating breadth, "
                                f"despite a {band_name} score")
                return "DISTRIBUTION", reasons
            return band_name, reasons

        # 4. ACCUMULATION -- from Neutral/Weak Bear/Strong Bear.
        if band_name in ("NEUTRAL", "WEAK_BEAR", "STRONG_BEAR"):
            score_improving = self._dimension_changed_by(None, scores, config.ACCUMULATION_SCORE_IMPROVEMENT_POINTS,
                                                          config.ACCUMULATION_SCORE_IMPROVEMENT_WINDOW,
                                                          composite_score=composite_score)
            vix_improving = self._dimension_changed_by("vix", scores, 0, config.ACCUMULATION_SCORE_IMPROVEMENT_WINDOW,
                                                         require_positive=True)
            range_pct = self._range_pct(nifty_df, as_of)
            tight_range = range_pct is not None and range_pct <= config.ACCUMULATION_RANGE_PCT_MAX
            if score_improving and vix_improving and tight_range:
                reasons.append(f"ACCUMULATION: composite score up >= {config.ACCUMULATION_SCORE_IMPROVEMENT_POINTS} pts "
                                f"over {config.ACCUMULATION_SCORE_IMPROVEMENT_WINDOW} sessions, VIX improving, "
                                f"20-day range {range_pct:.1f}% (basing)")
                return "ACCUMULATION", reasons

        # 5. SIDEWAYS refinement of NEUTRAL. Note: unlike DISTRIBUTION/ACCUMULATION,
        # this does NOT return early -- SIDEWAYS must still be eligible for the
        # HIGH_VOLATILITY overlay in step 6, so we only set raw_label here and let
        # execution fall through.
        raw_label = band_name
        if band_name == "NEUTRAL":
            nifty_slice = ind.slice_to_as_of(nifty_df, as_of)
            adx_val = None
            if len(nifty_slice) >= 20:
                adx_val = ind.compute_adx(nifty_slice, 14).iloc[-1]
            range_pct = self._range_pct(nifty_df, as_of)
            if adx_val is not None and adx_val < config.SIDEWAYS_ADX_MAX and \
               range_pct is not None and range_pct <= config.SIDEWAYS_RANGE_PCT_MAX:
                reasons.append(f"SIDEWAYS: NIFTY ADX14 {adx_val:.1f} (< {config.SIDEWAYS_ADX_MAX}), "
                                f"20-day range {range_pct:.1f}% (< {config.SIDEWAYS_RANGE_PCT_MAX}%)")
                raw_label = "SIDEWAYS"

        # 6. HIGH VOLATILITY overlay -- only when there's no directional signal to preserve.
        if raw_label in ("NEUTRAL", "SIDEWAYS") and vix_raw is not None and vix_raw >= config.HIGH_VOL_VIX_MIN:
            reasons.append(f"HIGH_VOLATILITY: VIX {vix_raw:.1f} elevated with no clear trend (base band was {raw_label})")
            return "HIGH_VOLATILITY", reasons

        return raw_label, reasons

    # -----------------------------------------------------------------
    # Hysteresis
    # -----------------------------------------------------------------
    def _apply_hysteresis(self, raw_label: str) -> str:
        if not self.history:
            return raw_label
        current_official = self.history[-1].regime
        if raw_label == current_official:
            return current_official
        if raw_label == "PANIC":
            return "PANIC"  # immediate entry, no confirmation delay
        confirm_needed = config.CONFIRMATION_DAYS
        recent_raw = [o.raw_regime for o in self.history[-(confirm_needed - 1):]] + [raw_label] if confirm_needed > 1 else [raw_label]
        if len(recent_raw) >= confirm_needed and all(r == raw_label for r in recent_raw[-confirm_needed:]):
            return raw_label
        return current_official

    # -----------------------------------------------------------------
    # Confidence
    # -----------------------------------------------------------------
    def _confidence(self, composite_score, official_label, scores, missing_count) -> int:
        band_name, lo, hi = _band_for_score(composite_score)
        half_width = max((hi - lo) / 2, 1e-6)
        center = (hi + lo) / 2
        distance = abs(composite_score - center)
        base = 50 + 50 * min(distance / half_width, 1.0)

        conf = base
        nifty_s, bank_s = scores["nifty_trend"].score, scores["banknifty_trend"].score
        if scores["nifty_trend"].available and scores["banknifty_trend"].available and abs(nifty_s - bank_s) > 25:
            conf *= config.NIFTY_BANKNIFTY_DIVERGENCE_PENALTY
        vix_raw = scores["vix"].raw_value
        if official_label in ("STRONG_BULL", "BULL") and vix_raw is not None and vix_raw > 25:
            conf *= config.TREND_VIX_CONTRADICTION_PENALTY
        conf *= (config.MISSING_DIMENSION_PENALTY ** missing_count)

        return int(max(config.CONFIDENCE_FLOOR, min(config.CONFIDENCE_CEILING, round(conf))))

    # -----------------------------------------------------------------
    # Small helpers over engine history / raw series
    # -----------------------------------------------------------------
    def _recent_official_regime_in(self, labels) -> bool:
        window = self.history[-config.RECOVERY_LOOKBACK_DAYS:]
        return any(o.regime in labels for o in window)

    def _dimension_changed_by(self, dim_name, scores, threshold_points, window,
                               composite_score=None, require_positive=False) -> bool:
        if len(self.history) < window:
            return False  # cold start -- not enough history to judge a trend yet
        past = self.history[-window]
        if dim_name is None:
            past_value, now_value = past.composite_score, composite_score
        else:
            if dim_name not in scores or not scores[dim_name].available or not past.dimension_scores.get(dim_name, DimensionScore("", 0, 0)).available:
                return False
            past_value, now_value = past.dimension_scores[dim_name].score, scores[dim_name].score
        delta = now_value - past_value
        if require_positive:
            return delta > 0
        return delta >= threshold_points

    def _advance_decline_counts(self, ad_df, as_of):
        df = ind.slice_to_as_of(ad_df, as_of)
        if df.empty:
            return None, None
        row = df.iloc[-1]
        return float(row.get("advances", float("nan"))), float(row.get("declines", float("nan")))

    def _range_pct(self, index_df, as_of):
        df = ind.slice_to_as_of(index_df, as_of)
        if len(df) < 20:
            return None
        recent = df.tail(20)
        high, low = recent["high"].max(), recent["low"].min()
        mid = (high + low) / 2
        if mid == 0:
            return None
        return float((high - low) / mid * 100)
