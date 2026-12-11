from __future__ import annotations

from functools import lru_cache

from sqlalchemy import create_engine, text
from sqlalchemy.engine import Engine

from app.config import settings


@lru_cache(maxsize=1)
def get_engine() -> Engine:
    return create_engine(
        settings.postgres_url,
        pool_pre_ping=True,
        pool_size=2,
        max_overflow=0,
        future=True,
    )


def ping_postgres(timeout_seconds: float = 3.0) -> None:
    engine = get_engine()
    with engine.connect() as connection:
        connection.execute(text("SELECT 1"))
        connection.commit()
