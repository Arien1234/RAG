from __future__ import annotations

from dataclasses import asdict, dataclass, field
from typing import Any


ELEMENT_TYPES = {
    "heading",
    "paragraph",
    "list",
    "table",
    "code",
    "image",
    "caption",
    "formula",
    "page",
    "hyperlink",
}


@dataclass
class Element:
    """Unified document element.

    Legacy fields `type` / `text` / `page` remain the primary API used by
    chunking and hierarchy. Newer aliases expose the Phase-2 contract.
    """

    type: str
    text: str
    level: int = 0
    page: int | None = None
    order: int = 0
    confidence: float = 1.0
    parser: str = ""
    parent_id: str | None = None
    element_id: str = ""
    section_path: list[str] = field(default_factory=list)
    table_data: list[list[str]] | None = None
    image_reference: str | None = None
    metadata: dict[str, Any] = field(default_factory=dict)

    def __post_init__(self) -> None:
        if self.type not in ELEMENT_TYPES:
            # Allow forward-compatible custom types but keep them discoverable.
            self.metadata.setdefault("unlisted_type", True)

    @property
    def element_type(self) -> str:
        return self.type

    @property
    def content(self) -> str:
        return self.text

    @property
    def page_number(self) -> int | None:
        return self.page

    def to_dict(self) -> dict[str, Any]:
        payload = asdict(self)
        payload["element_type"] = self.type
        payload["content"] = self.text
        payload["page_number"] = self.page
        return payload


@dataclass
class Document:
    document_id: str
    filename: str
    file_type: str
    title: str = ""
    source: str = ""
    metadata: dict[str, Any] = field(default_factory=dict)
    elements: list[Element] = field(default_factory=list)
    warnings: list[str] = field(default_factory=list)

    def ensure_title(self) -> None:
        if self.title.strip():
            return
        for element in self.elements:
            if element.type == "heading" and element.text.strip():
                self.title = element.text.strip()
                return
        self.title = self.filename

    def to_dict(self) -> dict[str, Any]:
        self.ensure_title()
        return {
            "document_id": self.document_id,
            "filename": self.filename,
            "file_type": self.file_type,
            "title": self.title,
            "source": self.source,
            "metadata": self.metadata,
            "warnings": self.warnings,
            "elements": [item.to_dict() for item in self.elements],
        }


def section_label(path: list[str]) -> str | None:
    cleaned = [part.strip() for part in path if part and part.strip()]
    return " / ".join(cleaned) if cleaned else None
