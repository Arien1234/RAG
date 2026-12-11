import asyncio
from unittest.mock import AsyncMock, MagicMock

from app.embedding.base import EmbeddedBatch, SparseVector
from app.indexing.service import IndexService


def test_index_chunks_builds_points_and_remembers_hash():
    store = MagicMock()
    store.sparse_ready.return_value = False
    store.build_point.side_effect = lambda **kwargs: MagicMock(id=kwargs["point_id"])
    embedder = MagicMock()
    embedder.get_model_name.return_value = "bge-m3"
    embedder.get_index_version.return_value = "4"
    embedder.get_dimension.return_value = 1024
    embedder.supports_sparse.return_value = False
    embedder.embed_documents = AsyncMock(
        return_value=EmbeddedBatch(
            dense=[[0.1] * 1024],
            sparse=[None],
            model_name="bge-m3",
            dimension=1024,
            index_version="4",
        )
    )
    duplicates = MagicMock()
    service = IndexService(store, embedder, duplicates)

    result = asyncio.run(
        service.index_chunks(
            document_id="11111111-1111-1111-1111-111111111111",
            tenant_id="t1",
            kb_id="k1",
            source_name="a.md",
            pieces=[{"content": "hello", "body": "hello", "chunk_id": "c1", "page_number": 1, "section": None}],
            content_hash="abc",
        )
    )
    assert result["chunk_count"] == 1
    assert result["content_hash"] == "abc"
    store.delete_document.assert_called_once()
    store.upsert.assert_called_once()
    duplicates.remember.assert_called_once()


def test_needs_reembed_when_preview_model_differs(monkeypatch):
    store = MagicMock()
    embedder = MagicMock()
    embedder.get_model_name.return_value = "bge-m3"
    embedder.get_index_version.return_value = "4"
    service = IndexService(store, embedder)
    monkeypatch.setattr("app.indexing.service.model_changed", lambda: False)
    assert service.needs_reembed({"index": {"embed_model": "old-model", "index_version": "1"}}) is True
    assert service.needs_reembed({"index": {"embed_model": "bge-m3", "index_version": "4"}}) is False
