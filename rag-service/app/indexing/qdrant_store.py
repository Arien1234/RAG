from __future__ import annotations

from typing import Any

from qdrant_client import QdrantClient
from qdrant_client.models import (
    Distance,
    FieldCondition,
    Filter,
    FilterSelector,
    MatchValue,
    Modifier,
    PayloadSchemaType,
    PointStruct,
    SparseVector,
    SparseVectorParams,
    VectorParams,
)

from app.config import settings
from app.core.logging import get_logger
from app.embedding.base import SparseVector as AppSparse
from app.indexing.version import load_index_meta, save_index_meta

logger = get_logger(__name__)


class VectorStore:
    """Qdrant adapter with dense (+ optional sparse) and payload indexes."""

    def __init__(self) -> None:
        self.client = QdrantClient(
            url=settings.qdrant_url,
            api_key=settings.qdrant_api_key or None,
            timeout=30,
            check_compatibility=False,
        )
        self.collection = settings.qdrant_collection
        self.dense_name = settings.dense_vector_name  # "" means unnamed default dense
        self.sparse_name = settings.sparse_vector_name

    def ensure(self) -> None:
        exists = self.client.collection_exists(self.collection)
        if not exists:
            vectors_config: Any
            if self.dense_name:
                vectors_config = {
                    self.dense_name: VectorParams(size=settings.vector_size, distance=Distance.COSINE)
                }
            else:
                vectors_config = VectorParams(size=settings.vector_size, distance=Distance.COSINE)
            sparse_config = None
            if settings.sparse_enabled:
                sparse_config = {
                    self.sparse_name: SparseVectorParams(modifier=Modifier.IDF),
                }
            self.client.create_collection(
                collection_name=self.collection,
                vectors_config=vectors_config,
                sparse_vectors_config=sparse_config,
            )
            logger.info("created qdrant collection %s sparse=%s", self.collection, bool(sparse_config))
        else:
            self._ensure_sparse()
            self._ensure_dimension()

        for field in ("tenant_id", "kb_id", "document_id", "content_hash", "index_version", "embed_model"):
            try:
                self.client.create_payload_index(
                    collection_name=self.collection,
                    field_name=field,
                    field_schema=PayloadSchemaType.KEYWORD,
                )
            except Exception:
                continue
        save_index_meta()

    def _ensure_sparse(self) -> None:
        if not settings.sparse_enabled:
            return
        try:
            info = self.client.get_collection(self.collection)
            existing = getattr(info.config.params, "sparse_vectors", None) or {}
            if self.sparse_name in existing:
                return
            # Best-effort: newer clients support create_sparse_vector.
            create = getattr(self.client, "create_sparse_vector", None)
            if callable(create):
                create(
                    collection_name=self.collection,
                    vector_name=self.sparse_name,
                    sparse_vector_params=SparseVectorParams(modifier=Modifier.IDF),
                )
                logger.info("added sparse vector %s to %s", self.sparse_name, self.collection)
                return

            points = int(getattr(info, "points_count", 0) or 0)
            # update_collection cannot invent a new sparse name on this Qdrant build;
            # empty collections can be recreated safely with sparse enabled.
            if points == 0:
                self.client.delete_collection(self.collection)
                vectors_config: Any
                if self.dense_name:
                    vectors_config = {
                        self.dense_name: VectorParams(size=settings.vector_size, distance=Distance.COSINE)
                    }
                else:
                    vectors_config = VectorParams(size=settings.vector_size, distance=Distance.COSINE)
                self.client.create_collection(
                    collection_name=self.collection,
                    vectors_config=vectors_config,
                    sparse_vectors_config={
                        self.sparse_name: SparseVectorParams(modifier=Modifier.IDF),
                    },
                )
                logger.info(
                    "recreated empty collection %s with sparse vector %s",
                    self.collection,
                    self.sparse_name,
                )
                return

            logger.warning(
                "collection %s missing sparse vector %s (%s points); "
                "sparse upserts will be skipped until rebuild/rechunk",
                self.collection,
                self.sparse_name,
                points,
            )
        except Exception as error:
            logger.warning("ensure sparse failed: %s", error)

    def _ensure_dimension(self) -> None:
        try:
            info = self.client.get_collection(self.collection)
            vectors = info.config.params.vectors
            size = None
            if isinstance(vectors, dict):
                key = self.dense_name or next(iter(vectors), None)
                if key is not None:
                    size = getattr(vectors[key], "size", None)
            else:
                size = getattr(vectors, "size", None)
            if size and int(size) != settings.vector_size:
                logger.warning(
                    "qdrant collection dim=%s settings dim=%s — rebuild required after model change",
                    size,
                    settings.vector_size,
                )
        except Exception as error:
            logger.warning("dimension check failed: %s", error)

    def sparse_ready(self) -> bool:
        if not settings.sparse_enabled:
            return False
        try:
            info = self.client.get_collection(self.collection)
            existing = getattr(info.config.params, "sparse_vectors", None) or {}
            return self.sparse_name in existing
        except Exception:
            return False

    def upsert(self, points: list[PointStruct]) -> None:
        if points:
            self.client.upsert(collection_name=self.collection, points=points, wait=True)

    def build_point(
        self,
        *,
        point_id: str,
        dense: list[float],
        sparse: AppSparse | None,
        payload: dict[str, Any],
    ) -> PointStruct:
        use_sparse = self.sparse_ready() and sparse is not None
        if self.dense_name and use_sparse:
            vector: Any = {
                self.dense_name: dense,
                self.sparse_name: SparseVector(indices=sparse.indices, values=sparse.values),
            }
        elif self.dense_name:
            vector = {self.dense_name: dense}
        elif use_sparse:
            # Unnamed dense + named sparse
            vector = {
                "": dense,
                self.sparse_name: SparseVector(indices=sparse.indices, values=sparse.values),
            }
        else:
            vector = dense
        return PointStruct(id=point_id, vector=vector, payload=payload)

    def search(
        self,
        vector: list[float],
        tenant_id: str,
        kb_id: str,
        limit: int,
        filters: dict[str, Any] | None = None,
    ) -> list:
        kwargs: dict[str, Any] = {
            "collection_name": self.collection,
            "query": vector,
            "query_filter": self._scope(tenant_id, kb_id, filters=filters),
            "limit": limit,
            "with_payload": True,
        }
        if self.dense_name:
            kwargs["using"] = self.dense_name
        result = self.client.query_points(**kwargs)
        return result.points

    def search_sparse(
        self,
        sparse: AppSparse,
        tenant_id: str,
        kb_id: str,
        limit: int,
    ) -> list:
        if not self.sparse_ready():
            return []
        result = self.client.query_points(
            collection_name=self.collection,
            query=SparseVector(indices=sparse.indices, values=sparse.values),
            using=self.sparse_name,
            query_filter=self._scope(tenant_id, kb_id),
            limit=limit,
            with_payload=True,
        )
        return result.points

    def delete_document(self, tenant_id: str, kb_id: str, document_id: str) -> None:
        scope = list(self._scope(tenant_id, kb_id).must or [])
        scope.append(FieldCondition(key="document_id", match=MatchValue(value=document_id)))
        document_filter = Filter(must=scope)
        self.client.delete(
            collection_name=self.collection,
            points_selector=FilterSelector(filter=document_filter),
            wait=True,
        )

    def count_document(self, tenant_id: str, kb_id: str, document_id: str) -> int:
        scope = list(self._scope(tenant_id, kb_id).must or [])
        scope.append(FieldCondition(key="document_id", match=MatchValue(value=document_id)))
        result = self.client.count(
            collection_name=self.collection,
            count_filter=Filter(must=scope),
            exact=True,
        )
        return int(getattr(result, "count", 0) or 0)

    def find_by_content_hash(self, tenant_id: str, kb_id: str, content_hash: str, limit: int = 5) -> list[dict]:
        if not content_hash:
            return []
        result = self.client.scroll(
            collection_name=self.collection,
            scroll_filter=Filter(
                must=[
                    FieldCondition(key="tenant_id", match=MatchValue(value=tenant_id)),
                    FieldCondition(key="kb_id", match=MatchValue(value=kb_id)),
                    FieldCondition(key="content_hash", match=MatchValue(value=content_hash)),
                ]
            ),
            limit=limit,
            with_payload=True,
            with_vectors=False,
        )
        points = result[0] if isinstance(result, tuple) else result
        items: list[dict] = []
        seen: set[str] = set()
        for point in points:
            payload = point.payload or {}
            doc_id = str(payload.get("document_id") or "")
            if not doc_id or doc_id in seen:
                continue
            seen.add(doc_id)
            items.append(
                {
                    "document_id": doc_id,
                    "source_name": payload.get("source_name"),
                    "content_hash": payload.get("content_hash"),
                    "index_version": payload.get("index_version"),
                    "embed_model": payload.get("embed_model"),
                }
            )
        return items

    def collection_info(self) -> dict[str, Any]:
        info = self.client.get_collection(self.collection)
        meta = load_index_meta()
        return {
            "collection": self.collection,
            "points_count": getattr(info, "points_count", None),
            "status": str(getattr(info, "status", "")),
            "sparse_ready": self.sparse_ready(),
            "meta": meta,
        }

    def _scope(self, tenant_id: str, kb_id: str, filters: dict[str, Any] | None = None) -> Filter:
        must = [
            FieldCondition(key="tenant_id", match=MatchValue(value=tenant_id)),
            FieldCondition(key="kb_id", match=MatchValue(value=kb_id)),
        ]
        for key, value in (filters or {}).items():
            if value is None or value == "":
                continue
            if key in {"document_id", "kind", "index_version", "embed_model", "content_hash"}:
                must.append(FieldCondition(key=key, match=MatchValue(value=str(value))))
        return Filter(must=must)
