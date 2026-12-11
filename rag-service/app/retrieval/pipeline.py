from __future__ import annotations

from typing import Any

from app.config import settings
from app.core.logging import get_logger
from app.embedding.base import EmbeddingProvider
from app.reranking.base import Reranker
from app.reranking import get_reranker
from app.retrieval.bm25 import bm25_rank
from app.retrieval.dedupe import dedupe_candidates
from app.retrieval.models import Candidate, from_point
from app.retrieval.parent_expand import expand_with_parents
from app.retrieval.rrf import reciprocal_rank_fusion
from app.vector_store import VectorStore

logger = get_logger(__name__)


class HybridRetriever:
    """Dense + BM25(+Sparse) → RRF → dedupe → rerank → parent expand."""

    def __init__(
        self,
        store: VectorStore,
        embedder: EmbeddingProvider,
        reranker: Reranker | None = None,
    ) -> None:
        self.store = store
        self.embedder = embedder
        self.reranker = reranker or get_reranker()

    async def retrieve(
        self,
        *,
        tenant_id: str,
        kb_id: str,
        question: str,
        retrieval_top_k: int,
        rerank_top_k: int,
        filters: dict[str, Any] | None = None,
        expand_parents: bool | None = None,
    ) -> dict[str, Any]:
        question = question.strip()
        if not question:
            raise ValueError("问题不能为空")

        prefetch = max(retrieval_top_k * 3, 12)
        embedded = await self.embedder.embed_query(question)

        dense_points = self.store.search(
            embedded.dense[0],
            tenant_id,
            kb_id,
            prefetch,
            filters=filters,
        )
        dense_list = [
            from_point(point, source="dense", rank=index, score=float(point.score or 0))
            for index, point in enumerate(dense_points, start=1)
            if (point.payload or {}).get("content")
        ]

        ranked_lists: dict[str, list[Candidate]] = {"dense": dense_list}

        # Sparse recall when collection supports it.
        sparse_vec = embedded.sparse[0] if embedded.sparse else None
        if sparse_vec is not None and self.store.sparse_ready():
            sparse_points = self.store.search_sparse(sparse_vec, tenant_id, kb_id, prefetch)
            sparse_list = [
                from_point(point, source="sparse", rank=index, score=float(point.score or 0))
                for index, point in enumerate(sparse_points, start=1)
                if (point.payload or {}).get("content")
            ]
            if sparse_list:
                ranked_lists["sparse"] = sparse_list

        # BM25 over dense(+sparse) candidate pool — always available lexical channel.
        pool: dict[str, Candidate] = {}
        for items in ranked_lists.values():
            for item in items:
                pool.setdefault(item.key, item)
        bm25_list = bm25_rank(question, list(pool.values()))
        if bm25_list:
            ranked_lists["bm25"] = bm25_list[:prefetch]

        fused = reciprocal_rank_fusion(ranked_lists, k=settings.rrf_k)
        fused = dedupe_candidates(fused)

        # Keep a wider set for reranker, then cut to rerank_top_k.
        rerank_input = fused[: max(prefetch, rerank_top_k)]
        reranked = self.reranker.rerank(question, rerank_input, top_k=rerank_top_k)

        do_expand = settings.parent_child_enabled if expand_parents is None else expand_parents
        final = expand_with_parents(reranked) if do_expand else reranked
        final = dedupe_candidates(final)

        logger.info(
            "retrieve kb=%s dense=%s sparse=%s bm25=%s fused=%s final=%s channels=%s",
            kb_id,
            len(dense_list),
            len(ranked_lists.get("sparse") or []),
            len(ranked_lists.get("bm25") or []),
            len(fused),
            len(final),
            list(ranked_lists),
        )
        return {
            "sources": [item.to_source() for item in final if item.content],
            "debug": {
                "channels": {name: len(items) for name, items in ranked_lists.items()},
                "fused": len(fused),
                "reranker": self.reranker.describe(),
                "parent_expanded": do_expand,
                "filters": filters or {},
            },
        }
