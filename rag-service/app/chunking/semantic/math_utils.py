from __future__ import annotations

import math


def cosine_similarity(a: list[float], b: list[float]) -> float:
    if not a or not b or len(a) != len(b):
        return 0.0
    dot = 0.0
    na = 0.0
    nb = 0.0
    for x, y in zip(a, b, strict=True):
        dot += x * y
        na += x * x
        nb += y * y
    if na <= 0.0 or nb <= 0.0:
        return 0.0
    return max(-1.0, min(1.0, dot / (math.sqrt(na) * math.sqrt(nb))))


def cosine_distance(a: list[float], b: list[float]) -> float:
    return 1.0 - cosine_similarity(a, b)


def percentile(values: list[float], pct: float) -> float:
    """Inclusive linear-interpolation percentile (numpy-compatible enough for thresholds).

    ``pct`` is on the 0–100 scale (e.g. 95 = 95th percentile).
    This is NOT a fixed cosine-similarity cutoff like 0.95.
    """
    if not values:
        raise ValueError("percentile requires a non-empty list")
    if len(values) == 1:
        return float(values[0])
    pct = max(0.0, min(100.0, float(pct)))
    ordered = sorted(float(v) for v in values)
    if pct <= 0:
        return ordered[0]
    if pct >= 100:
        return ordered[-1]
    rank = (len(ordered) - 1) * (pct / 100.0)
    low = int(math.floor(rank))
    high = int(math.ceil(rank))
    if low == high:
        return ordered[low]
    weight = rank - low
    return ordered[low] * (1.0 - weight) + ordered[high] * weight


def mean(values: list[float]) -> float:
    if not values:
        raise ValueError("mean requires a non-empty list")
    return sum(float(v) for v in values) / len(values)


def population_std(values: list[float]) -> float:
    if not values:
        raise ValueError("std requires a non-empty list")
    if len(values) == 1:
        return 0.0
    mu = mean(values)
    var = sum((float(v) - mu) ** 2 for v in values) / len(values)
    return math.sqrt(var)


def breakpoint_threshold(
    distances: list[float],
    *,
    method: str = "percentile",
    percentile_value: float = 95.0,
    std_amount: float = 3.0,
    iqr_amount: float = 1.5,
) -> float:
    """LangChain SemanticChunker-style distance threshold on *intra-doc* distances.

    - percentile: N-th percentile of distances (default N=95)
    - standard_deviation: mean + amount * population_std
    - interquartile: mean + amount * IQR (Q3-Q1)
    """
    if not distances:
        raise ValueError("breakpoint_threshold requires distances")
    key = (method or "percentile").strip().lower()
    if key in {"standard_deviation", "stddev", "std", "standard-deviation"}:
        return mean(distances) + float(std_amount) * population_std(distances)
    if key in {"interquartile", "iqr", "inter-quartile"}:
        q1 = percentile(distances, 25)
        q3 = percentile(distances, 75)
        return mean(distances) + float(iqr_amount) * (q3 - q1)
    # Default / unknown → percentile (never treat 0.95 as a similarity gate).
    return percentile(distances, percentile_value)
