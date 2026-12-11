from __future__ import annotations

from typing import Any


class AppRuntime:
    ollama: Any = None
    store: Any = None
    jobs: Any = None
    rag: Any = None
    embedder: Any = None
    indexer: Any = None


runtime = AppRuntime()
