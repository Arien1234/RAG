from __future__ import annotations

from abc import ABC, abstractmethod
from pathlib import Path

from app.structure.elements import Document


class ParseError(Exception):
    """Raised when a parser cannot extract usable content."""

    def __init__(self, message: str, *, parser: str = "", cause: Exception | None = None) -> None:
        super().__init__(message)
        self.parser = parser
        self.cause = cause
        self.message = message


class BaseParser(ABC):
    name: str = "base"
    extensions: tuple[str, ...] = ()

    @abstractmethod
    def parse(self, path: Path, *, document_id: str = "", source: str = "") -> Document:
        raise NotImplementedError

    def _empty_document(
        self,
        path: Path,
        *,
        document_id: str,
        source: str,
        file_type: str,
        reason: str,
    ) -> Document:
        raise ParseError(reason, parser=self.name)
