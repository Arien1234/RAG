from __future__ import annotations

import hashlib
from collections.abc import Callable, Sequence


class VersionedEmbedCache:
    """In-process cache for sentence-window embeddings. Keyed by model version."""

    def __init__(self, *, model_name: str, index_version: str) -> None:
        self.model_name = model_name
        self.index_version = index_version
        self._store: dict[str, list[float]] = {}
        self.hits = 0
        self.misses = 0

    def _key(self, text: str) -> str:
        digest = hashlib.sha256(text.encode("utf-8")).hexdigest()
        return f"{self.model_name}|{self.index_version}|{digest}"

    def get_many(
        self,
        texts: Sequence[str],
        embed_batch: Callable[[list[str]], list[list[float]]],
        *,
        batch_size: int = 8,
    ) -> list[list[float]]:
        results: list[list[float] | None] = [None] * len(texts)
        missing_idx: list[int] = []
        missing_texts: list[str] = []
        for index, text in enumerate(texts):
            cached = self._store.get(self._key(text))
            if cached is not None:
                results[index] = list(cached)
                self.hits += 1
            else:
                missing_idx.append(index)
                missing_texts.append(text)
                self.misses += 1

        for start in range(0, len(missing_texts), max(1, batch_size)):
            batch = missing_texts[start : start + batch_size]
            vectors = embed_batch(batch)
            if len(vectors) != len(batch):
                raise RuntimeError("Embedding batch size mismatch")
            for offset, vector in enumerate(vectors):
                abs_i = missing_idx[start + offset]
                text = missing_texts[start + offset]
                cloned = list(vector)
                self._store[self._key(text)] = cloned
                results[abs_i] = cloned

        out: list[list[float]] = []
        for item in results:
            if item is None:
                raise RuntimeError("Missing embedding after batch fill")
            out.append(item)
        return out
