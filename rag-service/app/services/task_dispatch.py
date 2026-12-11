from __future__ import annotations

import asyncio
from collections.abc import Coroutine
from pathlib import Path
from typing import Any

from app.config import settings
from app.core.logging import get_logger
from app.jobs import JobStore
from app.service import RagService
from app.tasks.ingest import ingest_file_task, ingest_url_task

logger = get_logger(__name__)


class TaskDispatcher:
    """Enqueue ingest work on Celery, with optional in-process asyncio fallback."""

    def __init__(self, rag: RagService, jobs: JobStore) -> None:
        self.rag = rag
        self.jobs = jobs
        self._background: set[asyncio.Task[Any]] = set()

    def enqueue_file(
        self,
        *,
        document_id: str,
        tenant_id: str,
        kb_id: str,
        source_name: str,
        path: Path,
    ) -> dict[str, str]:
        payload = {
            "status": "pending",
            "chunk_count": 0,
            "error": None,
            "source_name": source_name,
            "task_backend": settings.rag_task_backend,
        }
        self.jobs.put(document_id, payload)

        if settings.rag_task_backend == "asyncio":
            self._track(self.rag.ingest_path(document_id, tenant_id, kb_id, source_name, path))
            return {"document_id": document_id, "status": "pending", "task_backend": "asyncio"}

        async_result = ingest_file_task.delay(document_id, tenant_id, kb_id, source_name, str(path))
        payload = {**payload, "task_backend": "celery", "task_id": async_result.id}
        self.jobs.put(document_id, payload)
        logger.info("enqueued ingest_file document_id=%s task_id=%s", document_id, async_result.id)
        return {
            "document_id": document_id,
            "status": "pending",
            "task_backend": "celery",
            "task_id": async_result.id,
        }

    def enqueue_url(
        self,
        *,
        document_id: str,
        tenant_id: str,
        kb_id: str,
        url: str,
        previous_hash: str | None = None,
        force: bool = False,
    ) -> dict[str, str]:
        payload = {
            "status": "pending",
            "chunk_count": 0,
            "error": None,
            "source_name": url,
            "task_backend": settings.rag_task_backend,
        }
        self.jobs.put(document_id, payload)

        if settings.rag_task_backend == "asyncio":
            self._track(self.rag.ingest_url(document_id, tenant_id, kb_id, url, previous_hash, force))
            return {"document_id": document_id, "status": "pending", "task_backend": "asyncio"}

        async_result = ingest_url_task.delay(
            document_id,
            tenant_id,
            kb_id,
            url,
            previous_hash,
            force,
        )
        payload = {**payload, "task_backend": "celery", "task_id": async_result.id}
        self.jobs.put(document_id, payload)
        logger.info("enqueued ingest_url document_id=%s task_id=%s", document_id, async_result.id)
        return {
            "document_id": document_id,
            "status": "pending",
            "task_backend": "celery",
            "task_id": async_result.id,
        }

    def _track(self, coroutine: Coroutine[Any, Any, Any]) -> None:
        task = asyncio.create_task(coroutine)
        self._background.add(task)
        task.add_done_callback(self._background.discard)
