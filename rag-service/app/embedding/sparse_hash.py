from __future__ import annotations

import hashlib
import math
import re
from collections import Counter

from app.embedding.base import SparseEmbedding

_TOKEN = re.compile(r"[a-z0-9]+|[\u4e00-\u9fff]", re.IGNORECASE)


def tokenize(text: str) -> list[str]:
    lowered = text.lower()
    tokens = _TOKEN.findall(lowered)
    # Add adjacent CJK bigrams for better recall on Chinese.
    chars = [token for token in tokens if re.fullmatch(r"[\u4e00-\u9fff]", token)]
    bigrams = [chars[i] + chars[i + 1] for i in range(len(chars) - 1)]
    return tokens + bigrams


def _term_index(term: str, dim: int) -> int:
    digest = hashlib.blake2b(term.encode("utf-8"), digest_size=8).digest()
    return int.from_bytes(digest, "big") % dim


def encode_sparse(text: str, *, dim: int = 300_000, max_terms: int = 256) -> SparseEmbedding | None:
    """Hashing-trick TF sparse vector (local, no FastEmbed/GPU required).

    Values are BM25-like term weights without corpus IDF; Qdrant IDF modifier
    can refine scoring when enabled on the sparse vector config.
    """
    tokens = tokenize(text)
    if not tokens:
        return None
    counts = Counter(tokens)
    length = len(tokens)
    avg_len = 256.0
    k1 = 1.2
    b = 0.75
    scored: dict[int, float] = {}
    for term, tf in counts.most_common(max_terms):
        index = _term_index(term, dim)
        # BM25 TF component without IDF.
        denom = tf + k1 * (1 - b + b * length / avg_len)
        weight = ((tf * (k1 + 1)) / denom) if denom else 0.0
        if weight <= 0:
            continue
        scored[index] = scored.get(index, 0.0) + weight
    if not scored:
        return None
    pairs = sorted(scored.items(), key=lambda item: item[0])
    return SparseEmbedding(indices=[i for i, _ in pairs], values=[float(v) for _, v in pairs])


def encode_sparse_batch(texts: list[str], *, dim: int = 300_000) -> list[SparseEmbedding | None]:
    return [encode_sparse(text, dim=dim) for text in texts]
