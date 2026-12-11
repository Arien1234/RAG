from app.config import settings


def test_settings_exposes_postgres_and_celery_urls():
    assert settings.postgres_url.startswith("postgresql+psycopg://")
    assert "rag_db" in settings.postgres_url or settings.postgres_db
    assert settings.redis_url.startswith("redis://")
    assert settings.celery_broker_url.startswith("redis://")
    assert settings.rag_task_backend in {"celery", "asyncio"}


def test_storage_paths_resolve_under_repo():
    assert settings.uploads.exists()
    assert settings.processed.exists()
