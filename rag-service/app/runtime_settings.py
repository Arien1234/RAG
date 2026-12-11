import json
from copy import deepcopy
from pathlib import Path
from threading import RLock

from app.config import repo_root, settings

# Fitted to this PC: Ryzen 7 5800H, ~14GB RAM, no GPU offload.
# qwen3.5:9b stays loaded; thinking off and a small context keep it from swapping
# and dropping the HTTP connection ("fetch failed").
DEFAULTS = {
    "chat_model": "qwen3.5:9b",
    "embed_model": settings.ollama_embed_model,
    "temperature": 0.1,
    "num_ctx": 4096,
    "num_predict": 1024,
    "num_thread": 12,
    "think": False,
    "keep_alive": "30m",
    # Token budgets for Phase-3 structure/parent-child chunking.
    "chunk_size": 420,
    "chunk_overlap": 60,
    "parent_chunk_tokens": 1200,
    "retrieval_top_k": 6,
    "rerank_top_k": 3,
    # Generation (Phase 6)
    "history_turns": 4,
    "min_source_score": 0.0,
    "citation_overlap": True,
}

SETTINGS_PATH = repo_root() / "storage" / "settings.json"
_lock = RLock()
_cache: dict | None = None


def settings_path() -> Path:
    SETTINGS_PATH.parent.mkdir(parents=True, exist_ok=True)
    return SETTINGS_PATH


def _load() -> dict:
    current = deepcopy(DEFAULTS)
    path = settings_path()
    if path.exists():
        try:
            saved = json.loads(path.read_text(encoding="utf-8"))
            if isinstance(saved, dict):
                current.update({key: saved[key] for key in DEFAULTS if key in saved})
        except Exception:
            pass
    return _fit(current)


def _fit(current: dict) -> dict:
    current["chat_model"] = "qwen3.5:9b"
    current["think"] = False
    # Keep headroom for answers: Ollama desktop context should be >= this (prefer 8k on this PC).
    current["num_ctx"] = max(2048, min(8192, int(current.get("num_ctx") or 4096)))
    current["num_predict"] = max(768, min(1536, int(current.get("num_predict") or 1024)))
    current["num_thread"] = 12
    current["temperature"] = max(0.0, min(0.4, float(current.get("temperature") or 0.1)))
    current["keep_alive"] = "30m"
    current["retrieval_top_k"] = max(3, min(8, int(current.get("retrieval_top_k") or 6)))
    current["rerank_top_k"] = max(1, min(3, int(current.get("rerank_top_k") or 3)))
    current["rerank_top_k"] = min(current["rerank_top_k"], current["retrieval_top_k"])
    current["chunk_size"] = max(200, min(1200, int(current.get("chunk_size") or 420)))
    current["chunk_overlap"] = min(
        max(0, int(current.get("chunk_overlap") or 60)),
        max(0, current["chunk_size"] // 2),
    )
    current["parent_chunk_tokens"] = max(400, min(4000, int(current.get("parent_chunk_tokens") or 1200)))
    current["history_turns"] = max(0, min(8, int(current.get("history_turns") or 4)))
    current["min_source_score"] = max(0.0, min(1.0, float(current.get("min_source_score") or 0.0)))
    current["citation_overlap"] = bool(current.get("citation_overlap", True))
    return current


def get_runtime_settings() -> dict:
    global _cache
    with _lock:
        if _cache is None:
            _cache = _load()
        return deepcopy(_cache)


def update_runtime_settings(patch: dict) -> dict:
    global _cache
    with _lock:
        next_value = _load() if _cache is None else deepcopy(_cache)
        next_value["chat_model"] = "qwen3.5:9b"
        if "temperature" in patch:
            next_value["temperature"] = max(0.0, min(0.4, float(patch["temperature"])))
        if "num_ctx" in patch:
            next_value["num_ctx"] = max(2048, min(8192, int(patch["num_ctx"])))
        if "num_predict" in patch:
            next_value["num_predict"] = max(768, min(1536, int(patch["num_predict"])))
        if "chunk_size" in patch:
            next_value["chunk_size"] = max(200, min(1200, int(patch["chunk_size"])))
        if "chunk_overlap" in patch:
            overlap = max(0, min(400, int(patch["chunk_overlap"])))
            next_value["chunk_overlap"] = min(overlap, max(0, next_value["chunk_size"] // 2))
        if "parent_chunk_tokens" in patch:
            next_value["parent_chunk_tokens"] = max(400, min(4000, int(patch["parent_chunk_tokens"])))
        if "retrieval_top_k" in patch:
            next_value["retrieval_top_k"] = max(3, min(8, int(patch["retrieval_top_k"])))
        if "rerank_top_k" in patch:
            next_value["rerank_top_k"] = max(1, min(3, int(patch["rerank_top_k"])))
        if "history_turns" in patch:
            next_value["history_turns"] = max(0, min(8, int(patch["history_turns"])))
        if "min_source_score" in patch:
            next_value["min_source_score"] = max(0.0, min(1.0, float(patch["min_source_score"])))
        if "citation_overlap" in patch:
            next_value["citation_overlap"] = bool(patch["citation_overlap"])
        next_value = _fit(next_value)
        settings_path().write_text(json.dumps(next_value, ensure_ascii=False, indent=2), encoding="utf-8")
        _cache = next_value
        return deepcopy(next_value)
