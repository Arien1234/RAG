from __future__ import annotations

import uuid
from typing import Any

from app.config import settings
from app.core.logging import get_logger
from app.embedding.base import EmbeddingProvider
from app.indexing.duplicates import DuplicateIndex
from app.indexing.hashing import chunks_content_hash
from app.indexing.qdrant_store import VectorStore
from app.indexing.version import load_index_meta, model_changed, save_index_meta

logger = get_logger(__name__)


class IndexService:
    """Document indexing orchestration: embed → upsert → version/dedupe metadata."""

    def __init__(
        self,
        store: VectorStore,
        embedder: EmbeddingProvider,
        duplicates: DuplicateIndex | None = None,
    ) -> None:
        self.store = store
        self.embedder = embedder
        self.duplicates = duplicates or DuplicateIndex()

    def ensure(self) -> None:
        self.store.ensure()
        save_index_meta(
            {
                "embed_model": self.embedder.get_model_name(),
                "vector_size": self.embedder.get_dimension(),
                "index_version": self.embedder.get_index_version(),
                "sparse_enabled": self.embedder.supports_sparse(),
            }
        )

    async def index_chunks(
        self,
        *,
        document_id: str,
        tenant_id: str,
        kb_id: str,
        source_name: str,
        pieces: list[dict],
        content_hash: str | None = None,
        replace: bool = True,
    ) -> dict[str, Any]:
        if not pieces:
            raise ValueError("没有可索引的片段")
        digest = content_hash or chunks_content_hash(pieces)
        if replace:
            self.store.delete_document(tenant_id, kb_id, document_id)

        points = []
        batch_size = 4
        model_name = self.embedder.get_model_name()
        index_version = self.embedder.get_index_version()
        for start in range(0, len(pieces), batch_size):
            batch = pieces[start : start + batch_size]
            embedded = await self.embedder.embed_documents([item["content"] for item in batch])
            for offset, (item, dense, sparse) in enumerate(
                zip(batch, embedded.dense, embedded.sparse, strict=True)
            ):
                index = start + offset
                point_key = str(item.get("chunk_id") or index)
                point_id = str(uuid.uuid5(uuid.UUID(document_id), point_key))
                payload = {
                    "tenant_id": tenant_id,
                    "kb_id": kb_id,
                    "document_id": document_id,
                    "chunk_index": index,
                    "chunk_id": item.get("chunk_id"),
                    "parent_id": item.get("parent_id"),
                    "role": item.get("role") or "child",
                    "kind": item.get("kind"),
                    "token_count": item.get("token_count"),
                    "content": item["content"],
                    "source_name": source_name,
                    "page_number": item.get("page_number"),
                    "section": item.get("section"),
                    "content_hash": digest,
                    "index_version": index_version,
                    "embed_model": model_name,
                    **({"url": item["url"]} if item.get("url") else {}),
                    **({"canonical_url": item["canonical_url"]} if item.get("canonical_url") else {}),
                    **({"heading_path": item["heading_path"]} if item.get("heading_path") else {}),
                }
                points.append(
                    self.store.build_point(
                        point_id=point_id,
                        dense=dense,
                        sparse=sparse if self.embedder.supports_sparse() else None,
                        payload=payload,
                    )
                )
        self.store.upsert(points)
        self.duplicates.remember(
            tenant_id,
            kb_id,
            digest,
            document_id=document_id,
            source_name=source_name,
        )
        logger.info(
            "indexed document_id=%s chunks=%s model=%s version=%s sparse=%s",
            document_id,
            len(points),
            model_name,
            index_version,
            self.store.sparse_ready(),
        )
        return {
            "document_id": document_id,
            "chunk_count": len(points),
            "content_hash": digest,
            "embed_model": model_name,
            "index_version": index_version,
            "sparse_enabled": self.store.sparse_ready(),
        }

    async def rebuild_document(
        self,
        *,
        document_id: str,
        tenant_id: str,
        kb_id: str,
        source_name: str,
        pieces: list[dict],
        content_hash: str | None = None,
    ) -> dict[str, Any]:
        return await self.index_chunks(
            document_id=document_id,
            tenant_id=tenant_id,
            kb_id=kb_id,
            source_name=source_name,
            pieces=pieces,
            content_hash=content_hash,
            replace=True,
        )

    def delete_document(self, tenant_id: str, kb_id: str, document_id: str, content_hash: str | None = None) -> None:
        self.store.delete_document(tenant_id, kb_id, document_id)
        if content_hash:
            self.duplicates.forget(tenant_id, kb_id, content_hash)

    def check_duplicate(self, tenant_id: str, kb_id: str, content_hash: str) -> dict[str, Any]:
        found = self.duplicates.find(tenant_id, kb_id, content_hash)
        qdrant_hits = self.store.find_by_content_hash(tenant_id, kb_id, content_hash)
        return {
            "content_hash": content_hash,
            "duplicate": bool(found or qdrant_hits),
            "redis_hit": found,
            "qdrant_hits": qdrant_hits,
        }

    def needs_reembed(self, preview: dict[str, Any] | None) -> bool:
        if model_changed():
            return True
        if not preview:
            return True
        indexed = preview.get("index") or {}
        if str(indexed.get("embed_model") or "") != self.embedder.get_model_name():
            return True
        if str(indexed.get("index_version") or "") != self.embedder.get_index_version():
            return True
        return False

    def meta(self) -> dict[str, Any]:
        return {
            "provider": self.embedder.describe(),
            "store": self.store.collection_info(),
            "settings_meta": load_index_meta(),
            "model_changed": model_changed(),
        }
