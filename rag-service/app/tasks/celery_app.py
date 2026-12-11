from __future__ import annotations

from celery import Celery

from app.config import settings
from app.core.logging import setup_logging

setup_logging(settings.log_level)

celery = Celery(
    "rag_service",
    broker=settings.celery_broker_url,
    backend=settings.celery_result_url,
    include=["app.tasks.ingest"],
)

celery.conf.update(
    task_serializer="json",
    accept_content=["json"],
    result_serializer="json",
    timezone="Asia/Shanghai",
    enable_utc=True,
    task_track_started=True,
    task_acks_late=True,
    worker_prefetch_multiplier=1,
    broker_connection_retry_on_startup=True,
    task_always_eager=settings.celery_task_always_eager,
    task_eager_propagates=True,
)

celery.autodiscover_tasks(["app.tasks"])
