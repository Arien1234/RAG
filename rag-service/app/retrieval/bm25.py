from __future__ import annotations

import math
from collections import Counter

from app.embedding.sparse_lexical import tokenize
from app.retrieval.models import Candidate


def bm25_rank(
    query: str,
    candidates: list[Candidate],
    *,
    k1: float = 1.2,
    b: float = 0.75,
) -> list[Candidate]:
    """BM25 ranking over an in-memory candidate pool (second recall list for RRF)."""
    if not candidates:
        return []
    query_tokens = tokenize(query)
    if not query_tokens:
        return []

    docs = [tokenize(item.content) for item in candidates]
    doc_lens = [len(tokens) or 1 for tokens in docs]
    avgdl = sum(doc_lens) / len(doc_lens)
    df: Counter[str] = Counter()
    for tokens in docs:
        df.update(set(tokens))
    n = len(docs)

    scored: list[tuple[float, Candidate]] = []
    for item, tokens, doc_len in zip(candidates, docs, doc_lens, strict=True):
        tf = Counter(tokens)
        score = 0.0
        for term in query_tokens:
            if term not in tf:
                continue
            freq = tf[term]
            idf = math.log(1 + (n - df[term] + 0.5) / (df[term] + 0.5))
            denom = freq + k1 * (1 - b + b * doc_len / avgdl)
            score += idf * (freq * (k1 + 1)) / denom
        if score <= 0:
            continue
        clone = Candidate(
            key=item.key,
            document_id=item.document_id,
            source_name=item.source_name,
            content=item.content,
            page_number=item.page_number,
            section=item.section,
            chunk_id=item.chunk_id,
            parent_id=item.parent_id,
            kind=item.kind,
            index_version=item.index_version,
            payload=dict(item.payload),
        )
        clone.scores["bm25"] = score
        scored.append((score, clone))

    scored.sort(key=lambda pair: pair[0], reverse=True)
    ranked: list[Candidate] = []
    for rank, (score, item) in enumerate(scored, start=1):
        item.ranks["bm25"] = rank
        item.sources = ["bm25"]
        ranked.append(item)
    return ranked
