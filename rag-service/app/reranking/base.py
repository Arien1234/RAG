from __future__ import annotations

from abc import ABC, abstractmethod
from typing import Any

from app.retrieval.models import Candidate


class Reranker(ABC):
    @abstractmethod
    def rerank(self, query: str, candidates: list[Candidate], *, top_k: int) -> list[Candidate]:
        raise NotImplementedError

    def describe(self) -> dict[str, Any]:
        return {"name": self.__class__.__name__}
