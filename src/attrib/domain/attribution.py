"""Reference implementation of the rule-based models.

The production models are SQL (dbt/models/intermediate/int_attribution_rules.sql). This module is the
spec the SQL is tested against: same inputs, same credits.
"""

from __future__ import annotations

from collections.abc import Sequence
from dataclasses import dataclass
from enum import StrEnum

DIRECT = "Direct"


class Model(StrEnum):
    FIRST_TOUCH = "first_touch"
    LAST_TOUCH = "last_touch"
    LAST_NON_DIRECT = "last_non_direct"
    LINEAR = "linear"
    TIME_DECAY = "time_decay"
    POSITION_BASED = "position_based"


@dataclass(frozen=True, slots=True)
class Touch:
    channel: str
    days_before: float  # days between the session start and the conversion, >= 0


def credits(model: Model, touches: Sequence[Touch], half_life_days: float = 7.0) -> list[float]:
    """Credit per touch, in path order (oldest first). Sums to 1 for a non-empty path."""
    n = len(touches)
    if n == 0:
        return []
    match model:
        case Model.FIRST_TOUCH:
            return [1.0] + [0.0] * (n - 1)
        case Model.LAST_TOUCH:
            return [0.0] * (n - 1) + [1.0]
        case Model.LAST_NON_DIRECT:
            idx = max((i for i, t in enumerate(touches) if t.channel != DIRECT), default=n - 1)
            return [1.0 if i == idx else 0.0 for i in range(n)]
        case Model.LINEAR:
            return [1.0 / n] * n
        case Model.TIME_DECAY:
            weights = [2.0 ** (-t.days_before / half_life_days) for t in touches]
            total = sum(weights)
            return [w / total for w in weights]
        case Model.POSITION_BASED:
            if n == 1:
                return [1.0]
            if n == 2:
                return [0.5, 0.5]
            middle = 0.2 / (n - 2)
            return [0.4] + [middle] * (n - 2) + [0.4]
