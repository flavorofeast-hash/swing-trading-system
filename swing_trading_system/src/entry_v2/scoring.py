"""V2 composite scoring -- the same renormalize-on-missing pattern as
src.selection.scoring.composite_score (a missing dimension's weight is
redistributed proportionally across the available ones, never silently
defaulted), applied to config.SCORING_WEIGHTS_V2's dimension set
instead of V1's. Deliberately a separate, parallel implementation
(not a shared function taking a weights parameter) so that
src/selection/scoring.py -- Approved, production-stable per the M4.6
mandate -- is never touched by this package.
"""
from typing import Dict, List, Tuple

from src.entry_v2 import config as v2_config


def composite_score_v2(scores: Dict) -> Tuple[float, List[str]]:
    missing = [name for name, s in scores.items() if not s.available]
    available_weight = sum(w for name, w in v2_config.SCORING_WEIGHTS_V2.items()
                            if name in scores and scores[name].available)
    if available_weight <= 0:
        return 50.0, missing
    total = 0.0
    for name, weight in v2_config.SCORING_WEIGHTS_V2.items():
        if name not in scores or not scores[name].available or weight == 0:
            continue
        total += scores[name].score * (weight / available_weight)
    return float(total), missing
