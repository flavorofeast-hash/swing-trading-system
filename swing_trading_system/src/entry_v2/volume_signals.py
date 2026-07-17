"""Volume Dry-Up / Volume Expansion -- Entry Engine V2 Confirmation
Engine components (design blueprint Section 5, Model 3.7). Volume
dry-up alone carries no directional information; it is paired with the
Compression Score's structural context (compression.py) and used as
one leg of the Confirmation Engine, with Volume Expansion acting as
the actual entry trigger -- the session the compression visibly begins
to resolve (design blueprint Section 4.2 / 11.3 Step 5).
"""
from dataclasses import dataclass
from datetime import date
from typing import Optional
import pandas as pd

from src.entry_v2 import config as v2_config
from src.selection import indicators as ind


@dataclass
class VolumeSignalResult:
    dryup_detected: bool
    dryup_declining_sessions: int
    expansion_detected: bool
    expansion_ratio: Optional[float]
    available: bool = True
    detail: str = ""


def compute_volume_signals(df: pd.DataFrame, as_of: date) -> VolumeSignalResult:
    sliced = ind.slice_to_as_of(df, as_of)
    min_len = max(v2_config.VOLUME_DRYUP_LOOKBACK_DAYS, v2_config.VOLUME_EXPANSION_LOOKBACK_DAYS) + 1
    if len(sliced) < min_len:
        return VolumeSignalResult(False, 0, False, None, available=False,
                                   detail=f"Insufficient history ({len(sliced)} rows, need {min_len})")

    volume = sliced["volume"]

    # Dry-up: within the lookback window, count sessions whose volume
    # sits below that window's own running (expanding-from-window-
    # start) average -- a simple, explainable declining-trend proxy,
    # not a fitted slope or regression.
    dryup_window = volume.tail(v2_config.VOLUME_DRYUP_LOOKBACK_DAYS).reset_index(drop=True)
    running_mean = dryup_window.expanding().mean()
    declining_sessions = int((dryup_window < running_mean).sum())
    dryup_detected = declining_sessions >= v2_config.VOLUME_DRYUP_MIN_SESSIONS

    # Expansion: today's volume vs the trailing average excluding today.
    avg_vol = volume.iloc[-(v2_config.VOLUME_EXPANSION_LOOKBACK_DAYS + 1):-1].mean()
    last_vol = volume.iloc[-1]
    ratio = float(last_vol / avg_vol) if avg_vol > 0 else 0.0
    expansion_detected = ratio >= v2_config.VOLUME_EXPANSION_MIN_RATIO

    detail = (f"{declining_sessions}/{len(dryup_window)} declining session(s) in the dry-up window "
              f"(dry-up {'confirmed' if dryup_detected else 'not confirmed'}); "
              f"expansion ratio {ratio:.2f}x the {v2_config.VOLUME_EXPANSION_LOOKBACK_DAYS}-day average "
              f"({'confirmed' if expansion_detected else 'not confirmed'})")
    return VolumeSignalResult(dryup_detected=dryup_detected, dryup_declining_sessions=declining_sessions,
                               expansion_detected=expansion_detected, expansion_ratio=ratio,
                               available=True, detail=detail)
