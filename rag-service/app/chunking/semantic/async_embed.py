from __future__ import annotations

import asyncio
import concurrent.futures
from collections.abc import Awaitable, Callable, Sequence

from app.chunking.semantic.splitter import EmbedFn
from app.config import settings
from app.embedding.base import EmbeddingProvider


def run_coro_sync(coro: Awaitable):
    """Run async work from sync chunking (safe when already inside an event loop)."""
    try:
        asyncio.get_running_loop()
    except RuntimeError:
        return asyncio.run(coro)

    with concurrent.futures.ThreadPoolExecutor(max_workers=1) as pool:
        return pool.submit(asyncio.run, coro).result()


def make_sync_embed_fn(
    provider: EmbeddingProvider,
    *,
    batch_size: int | None = None,
) -> EmbedFn:
    size = max(1, int(batch_size or settings.semantic_embed_batch_size))

    async def _embed_all(texts: list[str]) -> list[list[float]]:
        vectors: list[list[float]] = []
        for start in range(0, len(texts), size):
            batch = texts[start : start + size]
            embedded = await provider.embed_documents(batch)
            vectors.extend(embedded.dense)
        return vectors

    def embed_fn(texts: list[str]) -> list[list[float]]:
        if not texts:
            return []
        return run_coro_sync(_embed_all(texts))

    return embed_fn


def make_async_embed_runner(
    provider: EmbeddingProvider,
    *,
    batch_size: int | None = None,
) -> Callable[[Sequence[str]], Awaitable[list[list[float]]]]:
    size = max(1, int(batch_size or settings.semantic_embed_batch_size))

    async def embed_all(texts: Sequence[str]) -> list[list[float]]:
        if not texts:
            return []
        vectors: list[list[float]] = []
        for start in range(0, len(texts), size):
            batch = list(texts[start : start + size])
            embedded = await provider.embed_documents(batch)
            vectors.extend(embedded.dense)
        return vectors

    return embed_all
