from __future__ import annotations

from typing import Any

import httpx
from redis import Redis

from app.config import settings
from app.core.db import ping_postgres
from app.core.logging import get_logger
from app.vector_store import VectorStore

logger = get_logger(__name__)


def _ok(detail: str | None = None) -> dict[str, Any]:
    payload: dict[str, Any] = {"status": "ok"}
    if detail:
        payload["detail"] = detail
    return payload


def _fail(detail: str) -> dict[str, Any]:
    return {"status": "error", "detail": detail[:300]}


def check_postgres() -> dict[str, Any]:
    try:
        ping_postgres()
        return _ok()
    except Exception as error:
        logger.warning("postgres health failed: %s", error)
        return _fail(str(error))


def check_redis() -> dict[str, Any]:
    try:
        client = Redis.from_url(settings.redis_url, decode_responses=True, socket_connect_timeout=2)
        if client.ping() is not True:
            return _fail("Redis ping failed")
        return _ok()
    except Exception as error:
        logger.warning("redis health failed: %s", error)
        return _fail(str(error))


def check_qdrant() -> dict[str, Any]:
    try:
        store = VectorStore()
        store.ensure()
        exists = store.client.collection_exists(store.collection)
        return _ok(f"collection={'ready' if exists else 'missing'}")
    except Exception as error:
        logger.warning("qdrant health failed: %s", error)
        return _fail(str(error))


def check_ollama() -> dict[str, Any]:
    try:
        with httpx.Client(base_url=settings.ollama_base_url, timeout=3.0) as client:
            response = client.get("/api/tags")
            response.raise_for_status()
            names = [str(item.get("name") or "") for item in (response.json().get("models") or [])]
            embed = settings.ollama_embed_model
            has_embed = any(item == embed or item.startswith(f"{embed}:") for item in names)
            if embed and not has_embed:
                return _fail(f"missing embed model: {embed}")
            return _ok(f"models={len(names)}")
    except Exception as error:
        logger.warning("ollama health failed: %s", error)
        return _fail(str(error))


def check_celery_broker() -> dict[str, Any]:
    """Broker reachability only; does not require an active worker."""
    return check_redis()


def collect_health(*, deep: bool = True) -> dict[str, Any]:
    checks = {
        "postgres": check_postgres() if deep else _ok("skipped"),
        "redis": check_redis() if deep else _ok("skipped"),
        "qdrant": check_qdrant() if deep else _ok("skipped"),
        "ollama": check_ollama() if deep else _ok("skipped"),
        "celery_broker": check_celery_broker() if deep else _ok("skipped"),
    }
    degraded = [name for name, result in checks.items() if result.get("status") != "ok"]
    status = "ok" if not degraded else "degraded"
    return {
        "status": status,
        "service": "rag",
        "task_backend": settings.rag_task_backend,
        "checks": checks,
        "degraded": degraded,
    }
