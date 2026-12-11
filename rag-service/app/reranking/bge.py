from __future__ import annotations

import time
from typing import Any

from app.config import settings
from app.core.logging import get_logger
from app.reranking.base import Reranker
from app.reranking.noop import NoopReranker
from app.retrieval.models import Candidate

logger = get_logger(__name__)


class BgeReranker(Reranker):
    """Optional BGE cross-encoder reranker.

    Tries FlagEmbedding first, then sentence-transformers CrossEncoder.
    Falls back to NoopReranker on import/runtime failure.
    """

    def __init__(
        self,
        model_name: str | None = None,
        *,
        device: str | None = None,
        timeout_seconds: float | None = None,
    ) -> None:
        self.model_name = model_name or settings.reranker_model
        self.device = device or settings.reranker_device
        self.timeout_seconds = timeout_seconds if timeout_seconds is not None else settings.reranker_timeout_seconds
        self._model: Any = None
        self._backend: str | None = None
        self._fallback = NoopReranker()
        self._load_error: str | None = None

    def _ensure_model(self) -> bool:
        if self._model is not None:
            return True
        if self._load_error:
            return False
        try:
            from FlagEmbedding import FlagReranker

            self._model = FlagReranker(self.model_name, use_fp16=False, device=self.device)
            self._backend = "flagembedding"
            return True
        except Exception as flag_error:
            logger.info("FlagEmbedding reranker unavailable: %s", flag_error)
        try:
            from sentence_transformers import CrossEncoder

            self._model = CrossEncoder(self.model_name, device=self.device)
            self._backend = "sentence_transformers"
            return True
        except Exception as st_error:
            self._load_error = str(st_error)
            logger.warning("BGE reranker unavailable, using noop: %s", st_error)
            return False

    def rerank(self, query: str, candidates: list[Candidate], *, top_k: int) -> list[Candidate]:
        if not candidates:
            return []
        if not settings.reranker_enabled or not self._ensure_model():
            return self._fallback.rerank(query, candidates, top_k=top_k)

        pairs = [[query, item.content] for item in candidates]
        started = time.perf_counter()
        try:
            if self._backend == "flagembedding":
                scores = self._model.compute_score(pairs, normalize=True)
            else:
                scores = self._model.predict(pairs)
            if time.perf_counter() - started > self.timeout_seconds:
                logger.warning("reranker timed out after %.2fs, falling back", self.timeout_seconds)
                return self._fallback.rerank(query, candidates, top_k=top_k)
        except Exception as error:
            logger.warning("reranker failed: %s", error)
            return self._fallback.rerank(query, candidates, top_k=top_k)

        if isinstance(scores, (int, float)):
            scores = [float(scores)]
        scored: list[tuple[float, Candidate]] = []
        for item, score in zip(candidates, scores, strict=False):
            value = float(score)
            item.rerank_score = value
            item.scores["rerank"] = value
            scored.append((value, item))
        scored.sort(key=lambda pair: pair[0], reverse=True)
        return [item for _, item in scored[:top_k]]

    def describe(self) -> dict[str, Any]:
        return {
            "name": "bge",
            "enabled": settings.reranker_enabled,
            "model": self.model_name,
            "device": self.device,
            "backend": self._backend,
            "load_error": self._load_error,
            "timeout_seconds": self.timeout_seconds,
        }
