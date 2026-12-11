"""Compatibility re-export — implementation lives in `app.indexing.qdrant_store`."""

from app.indexing.qdrant_store import VectorStore

__all__ = ["VectorStore"]
