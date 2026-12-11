from __future__ import annotations

import re

from app.retrieval.models import Candidate

_WS = re.compile(r"\s+")


def _normalize(text: str) -> str:
    return _WS.sub("", (text or "").strip().lower())


def dedupe_candidates(candidates: list[Candidate], *, similarity_threshold: float = 0.92) -> list[Candidate]:
    """Drop exact/near-duplicate chunks so one cluster does not fill the context."""
    kept: list[Candidate] = []
    seen_keys: set[str] = set()
    norms: list[str] = []
    for item in candidates:
        if item.key in seen_keys:
            continue
        norm = _normalize(item.content)
        if not norm:
            continue
        if any(_jaccard(norm, previous) >= similarity_threshold for previous in norms):
            continue
        seen_keys.add(item.key)
        norms.append(norm)
        kept.append(item)
    return kept


def _jaccard(left: str, right: str) -> float:
    if left == right:
        return 1.0
    # Character bigrams for short Chinese/English snippets.
    left_set = {left[i : i + 2] for i in range(max(0, len(left) - 1))}
    right_set = {right[i : i + 2] for i in range(max(0, len(right) - 1))}
    if not left_set or not right_set:
        return 0.0
    inter = len(left_set & right_set)
    union = len(left_set | right_set)
    return inter / union if union else 0.0
