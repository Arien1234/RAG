from __future__ import annotations

import asyncio
from pathlib import Path

from app.core.logging import get_logger
from app.embedding import get_embedding_provider
from app.indexing import IndexService
from app.jobs import JobStore
from app.ollama_client import OllamaClient
from app.service import RagService
from app.tasks.celery_app import celery
from app.vector_store import VectorStore

logger = get_logger(__name__)


def _build_service() -> tuple[RagService, OllamaClient]:
    ollama = OllamaClient()
    store = VectorStore()
    embedder = get_embedding_provider(ollama)
    indexer = IndexService(store, embedder)
    service = RagService(ollama, store, JobStore(), embedder=embedder, indexer=indexer)
    return service, ollama


async def _run_file(document_id: str, tenant_id: str, kb_id: str, source_name: str, path: str) -> None:
    service, ollama = _build_service()
    try:
        await service.ingest_path(document_id, tenant_id, kb_id, source_name, Path(path))
    finally:
        await ollama.close()


async def _run_url(
    document_id: str,
    tenant_id: str,
    kb_id: str,
    url: str,
    previous_hash: str | None,
    force: bool,
) -> None:
    service, ollama = _build_service()
    try:
        await service.ingest_url(document_id, tenant_id, kb_id, url, previous_hash, force)
    finally:
        await ollama.close()


@celery.task(name="rag.ingest_file", bind=True, max_retries=0)
def ingest_file_task(
    self,
    document_id: str,
    tenant_id: str,
    kb_id: str,
    source_name: str,
    path: str,
) -> dict[str, str]:
    logger.info("celery ingest_file start document_id=%s task_id=%s", document_id, self.request.id)
    asyncio.run(_run_file(document_id, tenant_id, kb_id, source_name, path))
    logger.info("celery ingest_file done document_id=%s", document_id)
    return {"document_id": document_id, "status": "done"}


@celery.task(name="rag.ingest_url", bind=True, max_retries=0)
def ingest_url_task(
    self,
    document_id: str,
    tenant_id: str,
    kb_id: str,
    url: str,
    previous_hash: str | None = None,
    force: bool = False,
) -> dict[str, str]:
    logger.info("celery ingest_url start document_id=%s task_id=%s", document_id, self.request.id)
    asyncio.run(_run_url(document_id, tenant_id, kb_id, url, previous_hash, force))
    logger.info("celery ingest_url done document_id=%s", document_id)
    return {"document_id": document_id, "status": "done"}
