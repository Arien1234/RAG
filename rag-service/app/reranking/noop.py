from __future__ import annotations

from app.reranking.base import Reranker
from app.retrieval.models import Candidate


class NoopReranker(Reranker):
    """Pass-through reranker used when BGE reranker is disabled or unavailable."""

    def rerank(self, query: str, candidates: list[Candidate], *, top_k: int) -> list[Candidate]:
        selected = candidates[:top_k]
        for item in selected:
            item.rerank_score = item.fused_score
            item.scores["rerank"] = item.fused_score
        return selected

    def describe(self) -> dict:
        return {"name": "noop", "enabled": False}
