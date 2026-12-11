"""Live dependency probes. Skip cleanly when infra is down."""

import pytest

from app.config import settings
from app.core.db import ping_postgres
from app.core.health import check_ollama, check_qdrant, check_redis


def test_postgres_ping():
    try:
        ping_postgres()
    except Exception as error:
        pytest.skip(f"postgres unavailable: {error}")


def test_redis_ping():
    result = check_redis()
    if result["status"] != "ok":
        pytest.skip(f"redis unavailable: {result.get('detail')}")


def test_qdrant_ping():
    result = check_qdrant()
    if result["status"] != "ok":
        pytest.skip(f"qdrant unavailable: {result.get('detail')}")


def test_ollama_ping():
    result = check_ollama()
    if result["status"] != "ok":
        pytest.skip(f"ollama unavailable: {result.get('detail')}")


def test_celery_app_imports():
    from app.tasks.celery_app import celery

    assert celery.main == "rag_service"
    assert settings.celery_broker_url
