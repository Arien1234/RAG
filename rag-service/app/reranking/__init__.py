"""Reranker providers."""

from app.config import settings
from app.reranking.base import Reranker
from app.reranking.bge import BgeReranker
from app.reranking.noop import NoopReranker


def get_reranker() -> Reranker:
    if settings.reranker_enabled:
        return BgeReranker()
    return NoopReranker()


__all__ = ["Reranker", "BgeReranker", "NoopReranker", "get_reranker"]
