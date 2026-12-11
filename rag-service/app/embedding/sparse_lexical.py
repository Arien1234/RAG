from __future__ import annotations

import hashlib
import math
import re
from collections import Counter

from app.embedding.base import SparseVector

_TOKEN = re.compile(r"[a-z0-9]{2,}|[\u4e00-\u9fff]")


def tokenize(text: str) -> list[str]:
    lowered = text.lower()
    words = re.findall(r"[a-z0-9]{2,}", lowered)
    chars = re.findall(r"[\u4e00-\u9fff]", lowered)
    bigrams = [chars[i] + chars[i + 1] for i in range(len(chars) - 1)]
    return words + chars + bigrams


def _hash_index(token: str, dim: int) -> int:
    digest = hashlib.md5(token.encode("utf-8")).hexdigest()
    return int(digest[:8], 16) % dim


def encode_sparse(text: str, *, dim: int = 30000, max_terms: int = 128) -> SparseVector | None:
    """Hashed TF sparse vector for lexical recall.

    This is a CPU-friendly stand-in until BGE-M3 sparse weights are available
    locally (FlagEmbedding/torch). Values are L2-normalized TF weights.
    """
    tokens = tokenize(text)
    if not tokens:
        return None
    counts = Counter(tokens)
    # Keep top terms by frequency then length.
    ranked = sorted(counts.items(), key=lambda item: (-item[1], -len(item[0])))[:max_terms]
    aggregated: dict[int, float] = {}
    for token, freq in ranked:
        index = _hash_index(token, dim)
        # Sublinear TF
        aggregated[index] = aggregated.get(index, 0.0) + 1.0 + math.log(freq)
    if not aggregated:
        return None
    norm = math.sqrt(sum(value * value for value in aggregated.values())) or 1.0
    indices = sorted(aggregated)
    values = [aggregated[index] / norm for index in indices]
    return SparseVector(indices=indices, values=values)
