"""Vector indexing and version management."""

from app.indexing.duplicates import DuplicateIndex
from app.indexing.hashing import chunks_content_hash, file_content_hash, text_content_hash
from app.indexing.qdrant_store import VectorStore
from app.indexing.service import IndexService
from app.indexing.version import load_index_meta, model_changed, save_index_meta

__all__ = [
    "DuplicateIndex",
    "IndexService",
    "VectorStore",
    "chunks_content_hash",
    "file_content_hash",
    "text_content_hash",
    "load_index_meta",
    "model_changed",
    "save_index_meta",
]
