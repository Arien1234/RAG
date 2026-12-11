from __future__ import annotations

from abc import ABC, abstractmethod
from dataclasses import dataclass
from typing import Any


@dataclass
class SparseVector:
    indices: list[int]
    values: list[float]

    def to_qdrant(self) -> dict[str, list]:
        return {"indices": self.indices, "values": self.values}


@dataclass
class EmbeddedBatch:
    dense: list[list[float]]
    sparse: list[SparseVector | None]
    model_name: str
    dimension: int
    index_version: str


class EmbeddingProvider(ABC):
    """Unified embedding interface — swap models without touching ingest/retrieval."""

    @abstractmethod
    async def embed_documents(self, texts: list[str]) -> EmbeddedBatch:
        raise NotImplementedError

    @abstractmethod
    async def embed_query(self, text: str) -> EmbeddedBatch:
        raise NotImplementedError

    @abstractmethod
    def get_dimension(self) -> int:
        raise NotImplementedError

    @abstractmethod
    def get_model_name(self) -> str:
        raise NotImplementedError

    @abstractmethod
    def get_index_version(self) -> str:
        raise NotImplementedError

    def supports_sparse(self) -> bool:
        return False

    def describe(self) -> dict[str, Any]:
        return {
            "model_name": self.get_model_name(),
            "dimension": self.get_dimension(),
            "index_version": self.get_index_version(),
            "supports_sparse": self.supports_sparse(),
        }
