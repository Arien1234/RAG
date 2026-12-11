from __future__ import annotations


class RagError(Exception):
    """Base error for AI service business failures."""

    code: str = "rag_error"

    def __init__(self, message: str, *, code: str | None = None) -> None:
        super().__init__(message)
        if code:
            self.code = code
        self.message = message


class ConfigError(RagError):
    code = "config_error"


class DependencyError(RagError):
    code = "dependency_error"


class IngestError(RagError):
    code = "ingest_error"
