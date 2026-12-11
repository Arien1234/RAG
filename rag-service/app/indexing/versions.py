from __future__ import annotations

import json
from pathlib import Path
from typing import Any

from app.config import repo_root, settings

META_PATH = repo_root() / "storage" / "index_meta.json"


def meta_path() -> Path:
    META_PATH.parent.mkdir(parents=True, exist_ok=True)
    return META_PATH


def default_meta() -> dict[str, Any]:
    return {
        "collection": settings.qdrant_collection,
        "embed_model": settings.ollama_embed_model,
        "vector_size": settings.vector_size,
        "index_version": settings.index_version,
        "sparse_enabled": settings.sparse_enabled,
        "sparse_vector_name": settings.sparse_vector_name,
        "dense_vector_name": settings.dense_vector_name,
    }


def load_index_meta() -> dict[str, Any]:
    path = meta_path()
    current = default_meta()
    if path.exists():
        try:
            saved = json.loads(path.read_text(encoding="utf-8"))
            if isinstance(saved, dict):
                current.update(saved)
        except Exception:
            pass
    return current


def save_index_meta(patch: dict[str, Any] | None = None) -> dict[str, Any]:
    current = load_index_meta()
    if patch:
        current.update(patch)
    # Always align runtime defaults for critical fields when explicitly saving.
    current.setdefault("collection", settings.qdrant_collection)
    path = meta_path()
    path.write_text(json.dumps(current, ensure_ascii=False, indent=2), encoding="utf-8")
    return current


def model_changed(embed_model: str, index_version: str) -> bool:
    meta = load_index_meta()
    return meta.get("embed_model") != embed_model or meta.get("index_version") != index_version
