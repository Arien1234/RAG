from qdrant_client import QdrantClient
from qdrant_client.models import (
    Distance,
    FieldCondition,
    Filter,
    FilterSelector,
    MatchValue,
    PayloadSchemaType,
    PointStruct,
    VectorParams,
)

from app.config import settings


class VectorStore:
    def __init__(self) -> None:
        self.client = QdrantClient(url=settings.qdrant_url, api_key=settings.qdrant_api_key or None, timeout=30)
        self.collection = settings.qdrant_collection

    def ensure(self) -> None:
        if not self.client.collection_exists(self.collection):
            self.client.create_collection(
                collection_name=self.collection,
                vectors_config=VectorParams(size=settings.vector_size, distance=Distance.COSINE),
            )
        for field in ("tenant_id", "kb_id", "document_id"):
            try:
                self.client.create_payload_index(
                    collection_name=self.collection,
                    field_name=field,
                    field_schema=PayloadSchemaType.KEYWORD,
                )
            except Exception:
                continue

    def upsert(self, points: list[PointStruct]) -> None:
        if points:
            self.client.upsert(collection_name=self.collection, points=points, wait=True)

    def search(self, vector: list[float], tenant_id: str, kb_id: str, limit: int) -> list:
        result = self.client.query_points(
            collection_name=self.collection,
            query=vector,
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

    def _scope(self, tenant_id: str, kb_id: str) -> Filter:
        return Filter(
            must=[
                FieldCondition(key="tenant_id", match=MatchValue(value=tenant_id)),
                FieldCondition(key="kb_id", match=MatchValue(value=kb_id)),
            ]
        )
