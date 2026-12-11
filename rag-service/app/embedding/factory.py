from __future__ import annotations

from app.config import settings
from app.embedding.base import EmbeddingProvider
from app.embedding.bge_m3 import BgeM3EmbeddingProvider
from app.ollama_client import OllamaClient


def get_embedding_provider(ollama: OllamaClient | None = None) -> EmbeddingProvider:
    provider = (settings.embedding_provider or "bge-m3").lower()
    if provider in {"bge-m3", "bge_m3", "ollama-bge-m3"}:
        return BgeM3EmbeddingProvider(ollama=ollama)
    raise ValueError(f"未知 Embedding Provider：{provider}")
