from __future__ import annotations

from dataclasses import asdict, dataclass, field
from typing import Any
from uuid import uuid4

from app.chunking.tokens import count_tokens


@dataclass
class ChunkRecord:
    body: str
    kind: str = "paragraph"
    section: str | None = None
    page_number: int | None = None
    role: str = "child"  # parent | child
    chunk_id: str = ""
    parent_id: str | None = None
    heading_path: list[str] = field(default_factory=list)
    element_ids: list[str] = field(default_factory=list)
    metadata: dict[str, Any] = field(default_factory=dict)
    token_count: int = 0
    indexable: bool = True

    def __post_init__(self) -> None:
        if not self.chunk_id:
            self.chunk_id = str(uuid4())
        if not self.token_count:
            self.token_count = count_tokens(self.body)

    @property
    def content(self) -> str:
        return f"{self.section}\n{self.body}" if self.section else self.body

    def to_dict(self) -> dict[str, Any]:
        payload = asdict(self)
        payload["content"] = self.content
        return payload

    def as_ingest_piece(self) -> dict[str, Any]:
        """Shape expected by RagService embedding / preview."""
        return {
            "content": self.content,
            "body": self.body,
            "page_number": self.page_number,
            "section": self.section,
            "kind": self.kind,
            "role": self.role,
            "chunk_id": self.chunk_id,
            "parent_id": self.parent_id,
            "heading_path": list(self.heading_path),
            "element_ids": list(self.element_ids),
            "token_count": self.token_count,
            "indexable": self.indexable,
            "metadata": dict(self.metadata),
        }
