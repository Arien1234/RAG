from __future__ import annotations

from fastapi import APIRouter, Query

from app.core.health import collect_health

router = APIRouter(tags=["health"])


@router.get("/health")
def health(deep: bool = Query(default=True, description="Probe postgres/redis/qdrant/ollama")) -> dict:
    return collect_health(deep=deep)
