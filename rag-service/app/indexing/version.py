from __future__ import annotations

import json
from copy import deepcopy
from pathlib import Path
from threading import RLock
from typing import Any

from app.config import repo_root, settings

_lock = RLock()
_META_NAME = "index_meta.json"


def meta_path() -> Path:
    path = repo_root() / "storage" / _META_NAME
    path.parent.mkdir(parents=True, exist_ok=True)
    return path


def default_meta() -> dict[str, Any]:
    return {
        "collection": settings.qdrant_collection,
        "embed_model": settings.ollama_embed_model,
        "vector_size": settings.vector_size,
        "index_version": settings.index_version,
        "sparse_enabled": settings.sparse_enabled,
        "sparse_name": settings.sparse_vector_name,
        "dense_name": settings.dense_vector_name,
    }


def load_index_meta() -> dict[str, Any]:
    with _lock:
        current = default_meta()
        path = meta_path()
        if path.exists():
            try:
                saved = json.loads(path.read_text(encoding="utf-8"))
                if isinstance(saved, dict):
                    current.update(saved)
            except Exception:
                pass
        return deepcopy(current)


def save_index_meta(patch: dict[str, Any] | None = None) -> dict[str, Any]:
    with _lock:
        current = load_index_meta()
        if patch:
            current.update(patch)
        # Always sync live settings that define compatibility.
        current["collection"] = settings.qdrant_collection
        current["embed_model"] = settings.ollama_embed_model
        current["vector_size"] = settings.vector_size
        current["index_version"] = settings.index_version
        current["sparse_enabled"] = settings.sparse_enabled
        current["sparse_name"] = settings.sparse_vector_name
        current["dense_name"] = settings.dense_vector_name
        meta_path().write_text(json.dumps(current, ensure_ascii=False, indent=2), encoding="utf-8")
        return deepcopy(current)


def model_changed(meta: dict[str, Any] | None = None) -> bool:
    current = meta or load_index_meta()
    return (
        str(current.get("embed_model") or "") != settings.ollama_embed_model
        or int(current.get("vector_size") or 0) != settings.vector_size
        or str(current.get("index_version") or "") != settings.index_version
    )
