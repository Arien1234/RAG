import json

from redis import Redis

from app.config import settings


class JobStore:
    def __init__(self) -> None:
        self._memory: dict[str, dict] = {}
        self._redis: Redis | None = None
        try:
            client = Redis.from_url(settings.redis_url, decode_responses=True, socket_connect_timeout=2)
            client.ping()
            self._redis = client
        except Exception:
            self._redis = None

    def put(self, document_id: str, payload: dict) -> dict:
        self._memory[document_id] = payload
        if self._redis is not None:
            self._redis.set(f"rag:doc:{document_id}", json.dumps(payload, ensure_ascii=False), ex=60 * 60 * 24 * 7)
        return payload

    def get(self, document_id: str) -> dict | None:
        if self._redis is not None:
            raw = self._redis.get(f"rag:doc:{document_id}")
            if isinstance(raw, str):
                return json.loads(raw)
        return self._memory.get(document_id)
