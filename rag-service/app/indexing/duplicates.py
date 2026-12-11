from __future__ import annotations

import json
from typing import Any

from redis import Redis

from app.config import settings
from app.core.logging import get_logger

logger = get_logger(__name__)


class DuplicateIndex:
    """Tracks content hashes per tenant/kb to detect duplicate uploads."""

    def __init__(self) -> None:
        self._memory: dict[str, str] = {}
        self._redis: Redis | None = None
        try:
            client = Redis.from_url(settings.redis_url, decode_responses=True, socket_connect_timeout=2)
            client.ping()
            self._redis = client
        except Exception as error:
            logger.warning("duplicate index redis unavailable: %s", error)
            self._redis = None

    def _key(self, tenant_id: str, kb_id: str, content_hash: str) -> str:
        return f"rag:dup:{tenant_id}:{kb_id}:{content_hash}"

    def find(self, tenant_id: str, kb_id: str, content_hash: str) -> dict[str, Any] | None:
        if not content_hash:
            return None
        key = self._key(tenant_id, kb_id, content_hash)
        if self._redis is not None:
            raw = self._redis.get(key)
            if isinstance(raw, str) and raw:
                try:
                    return json.loads(raw)
                except Exception:
                    return {"document_id": raw}
        raw = self._memory.get(key)
        if raw:
            try:
                return json.loads(raw)
            except Exception:
                return {"document_id": raw}
        return None

    def remember(
        self,
        tenant_id: str,
        kb_id: str,
        content_hash: str,
        *,
        document_id: str,
        source_name: str = "",
    ) -> None:
        if not content_hash:
            return
        payload = json.dumps(
            {"document_id": document_id, "source_name": source_name, "content_hash": content_hash},
            ensure_ascii=False,
        )
        key = self._key(tenant_id, kb_id, content_hash)
        self._memory[key] = payload
        if self._redis is not None:
            self._redis.set(key, payload, ex=60 * 60 * 24 * 90)

    def forget(self, tenant_id: str, kb_id: str, content_hash: str) -> None:
        if not content_hash:
            return
        key = self._key(tenant_id, kb_id, content_hash)
        self._memory.pop(key, None)
        if self._redis is not None:
            self._redis.delete(key)
