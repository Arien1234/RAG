from __future__ import annotations

from app.config import settings
from app.embedding.base import EmbeddedBatch, EmbeddingProvider
from app.embedding.sparse_lexical import encode_sparse
from app.ollama_client import OllamaClient
from app.runtime_settings import get_runtime_settings


class BgeM3EmbeddingProvider(EmbeddingProvider):
    """BGE-M3 dense via Ollama + optional lexical sparse for hybrid recall."""

    def __init__(
        self,
        ollama: OllamaClient | None = None,
        *,
        enable_sparse: bool | None = None,
        index_version: str | None = None,
    ) -> None:
        self._ollama = ollama or OllamaClient()
        self._owns_client = ollama is None
        self._enable_sparse = settings.sparse_enabled if enable_sparse is None else enable_sparse
        self._index_version = index_version or settings.index_version

    async def close(self) -> None:
        if self._owns_client:
            await self._ollama.close()

    def get_dimension(self) -> int:
        return settings.vector_size

    def get_model_name(self) -> str:
        runtime = get_runtime_settings()
        return str(runtime.get("embed_model") or settings.ollama_embed_model)

    def get_index_version(self) -> str:
        return self._index_version

    def supports_sparse(self) -> bool:
        return self._enable_sparse

    async def embed_documents(self, texts: list[str]) -> EmbeddedBatch:
        dense = await self._ollama.embed(texts) if texts else []
        sparse = [encode_sparse(text) if self._enable_sparse else None for text in texts]
        for vector in dense:
            if len(vector) != self.get_dimension():
                raise RuntimeError(
                    f"Embedding 维度是 {len(vector)}，期望 {self.get_dimension()}（模型 {self.get_model_name()}）"
                )
        return EmbeddedBatch(
            dense=dense,
            sparse=sparse,
            model_name=self.get_model_name(),
            dimension=self.get_dimension(),
            index_version=self.get_index_version(),
        )

    async def embed_query(self, text: str) -> EmbeddedBatch:
        return await self.embed_documents([text])
