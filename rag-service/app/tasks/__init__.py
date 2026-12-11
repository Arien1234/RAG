"""Celery workers and ingest task entrypoints."""

from app.tasks.celery_app import celery
from app.tasks.ingest import ingest_file_task, ingest_url_task

__all__ = ["celery", "ingest_file_task", "ingest_url_task"]
