"""First-order Markov chain attribution with removal effects.

States: start, one per channel, conversion, null. Paths come aggregated (path, conversions, nulls).
P(conversion) is solved as an absorbing chain. The removal effect of channel c is
1 - P(conversion with c removed) / P(conversion), where removing c sends its traffic to null.
"""

from __future__ import annotations

from collections.abc import Iterable, Sequence
from dataclasses import dataclass
from itertools import pairwise

import numpy as np

START, CONV, NULL = "(start)", "(conversion)", "(null)"


@dataclass(frozen=True, slots=True)
class PathCount:
    path: tuple[str, ...]
    conversions: int
    nulls: int


@dataclass(frozen=True, slots=True)
class ChannelEffect:
    channel: str
    removal_effect: float
    share: float


@dataclass(frozen=True, slots=True)
class MarkovResult:
    conversion_probability: float
    effects: tuple[ChannelEffect, ...]
    paths: int
    journeys: int


def _transitions(paths: Iterable[PathCount]) -> tuple[list[str], np.ndarray]:
    counts: dict[tuple[str, str], float] = {}
    channels: set[str] = set()
    for p in paths:
        if not p.path:
            continue
        channels.update(p.path)
        steps = [START, *p.path]
        weight = p.conversions + p.nulls
        for a, b in pairwise(steps):
            counts[(a, b)] = counts.get((a, b), 0.0) + weight
        last = p.path[-1]
        if p.conversions:
            counts[(last, CONV)] = counts.get((last, CONV), 0.0) + p.conversions
        if p.nulls:
            counts[(last, NULL)] = counts.get((last, NULL), 0.0) + p.nulls
    states = [START, *sorted(channels), CONV, NULL]
    index = {s: i for i, s in enumerate(states)}
    m = np.zeros((len(states), len(states)))
    for (a, b), c in counts.items():
        m[index[a], index[b]] += c
    rows = m.sum(axis=1, keepdims=True)
    with np.errstate(invalid="ignore", divide="ignore"):
        probs = np.where(rows > 0, m / rows, 0.0)
    probs[index[CONV], index[CONV]] = 1.0
    probs[index[NULL], index[NULL]] = 1.0
    return states, probs


def _p_conversion(states: Sequence[str], probs: np.ndarray, removed: str | None = None) -> float:
    p = probs.copy()
    n = len(states)
    conv, null = n - 2, n - 1
    if removed is not None:
        r = states.index(removed)
        moved = p[:, r].copy()
        p[:, r] = 0.0
        p[:, null] += moved
        p[r, :] = 0.0
        p[r, null] = 1.0
    transient = list(range(n - 2))
    q = p[np.ix_(transient, transient)]
    b = p[np.ix_(transient, [conv])]
    # Absorption probabilities: (I - Q)^-1 B. lstsq handles states with no outgoing traffic.
    absorbed = np.linalg.lstsq(np.eye(len(transient)) - q, b, rcond=None)[0]
    return float(absorbed[0, 0])


def markov_attribution(paths: Sequence[PathCount]) -> MarkovResult:
    usable = [p for p in paths if p.path and (p.conversions or p.nulls)]
    journeys = sum(p.conversions + p.nulls for p in usable)
    if not usable or not any(p.conversions for p in usable):
        return MarkovResult(0.0, (), len(usable), journeys)
    states, probs = _transitions(usable)
    base = _p_conversion(states, probs)
    channels = states[1:-2]
    effects = {c: max(0.0, 1.0 - _p_conversion(states, probs, c) / base) for c in channels}
    total = sum(effects.values())
    out = tuple(
        ChannelEffect(c, effects[c], effects[c] / total if total else 0.0)
        for c in sorted(channels, key=lambda c: -effects[c])
    )
    return MarkovResult(base, out, len(usable), journeys)


def parse_path(path: str, sep: str = " > ") -> tuple[str, ...]:
    return tuple(part for part in path.split(sep) if part)
