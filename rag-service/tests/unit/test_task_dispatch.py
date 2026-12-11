from pathlib import Path
from unittest.mock import MagicMock

from app.services.task_dispatch import TaskDispatcher


def test_enqueue_file_asyncio_backend(monkeypatch):
    monkeypatch.setattr("app.services.task_dispatch.settings.rag_task_backend", "asyncio")
    jobs = MagicMock()
    rag = MagicMock()
    rag.ingest_path = MagicMock(return_value=MagicMock())  # coroutine placeholder
    dispatcher = TaskDispatcher(rag, jobs)

    # Avoid creating a real asyncio task without a running loop: stub _track.
    tracked = []
    dispatcher._track = tracked.append  # type: ignore[method-assign]

    result = dispatcher.enqueue_file(
        document_id="doc-1",
        tenant_id="t1",
        kb_id="k1",
        source_name="a.md",
        path=Path("dummy.md"),
    )
    assert result["status"] == "pending"
    assert result["task_backend"] == "asyncio"
    jobs.put.assert_called()
    assert tracked


def test_enqueue_file_celery_backend(monkeypatch):
    monkeypatch.setattr("app.services.task_dispatch.settings.rag_task_backend", "celery")
    jobs = MagicMock()
    rag = MagicMock()
    fake = MagicMock()
    fake.id = "task-123"
    monkeypatch.setattr("app.services.task_dispatch.ingest_file_task.delay", MagicMock(return_value=fake))

    dispatcher = TaskDispatcher(rag, jobs)
    result = dispatcher.enqueue_file(
        document_id="doc-2",
        tenant_id="t1",
        kb_id="k1",
        source_name="b.md",
        path=Path("dummy.md"),
    )
    assert result["task_backend"] == "celery"
    assert result["task_id"] == "task-123"
    assert result["status"] == "pending"
