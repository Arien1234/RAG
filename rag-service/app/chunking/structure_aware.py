"""Legacy structure-aware helpers.

Prefer `app.chunking.pipeline.chunk_document` / `build_chunks`.
"""

from app.chunking.pipeline import build_chunks, structure_aware_children

__all__ = ["build_chunks", "structure_aware_children"]
