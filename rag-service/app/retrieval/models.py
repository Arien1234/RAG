from __future__ import annotations

from dataclasses import dataclass, field
from typing import Any


@dataclass
class Candidate:
    key: str
    document_id: str
    source_name: str
    content: str
    page_number: int | None = None
    section: str | None = None
    chunk_id: str | None = None
    parent_id: str | None = None
    kind: str | None = None
    index_version: str | None = None
    payload: dict[str, Any] = field(default_factory=dict)
    scores: dict[str, float] = field(default_factory=dict)
    ranks: dict[str, int] = field(default_factory=dict)
    sources: list[str] = field(default_factory=list)
    fused_score: float = 0.0
    rerank_score: float | None = None

    def to_source(self) -> dict[str, Any]:
        return {
            "document_id": self.document_id,
            "source_name": self.source_name,
            "page_number": self.page_number,
            "section": self.section,
            "content": self.content,
            "score": round(self.rerank_score if self.rerank_score is not None else self.fused_score, 4),
            "chunk_id": self.chunk_id,
            "parent_id": self.parent_id,
            "index_version": self.index_version,
            "retrieval": {
                "sources": list(self.sources),
                "ranks": dict(self.ranks),
                "scores": {key: round(value, 6) for key, value in self.scores.items()},
                "fused_score": round(self.fused_score, 6),
                "rerank_score": None if self.rerank_score is None else round(self.rerank_score, 6),
            },
        }


def candidate_key(payload: dict[str, Any]) -> str:
    chunk_id = str(payload.get("chunk_id") or "")
    if chunk_id:
        return chunk_id
    document_id = str(payload.get("document_id") or "")
    index = payload.get("chunk_index")
    content = str(payload.get("content") or "")
    return f"{document_id}:{index}:{hash(content) & 0xFFFFFFFF}"


def from_point(point: Any, *, source: str, rank: int, score: float) -> Candidate:
    payload = dict(point.payload or {})
    content = str(payload.get("content") or "")
    item = Candidate(
        key=candidate_key(payload),
        document_id=str(payload.get("document_id") or ""),
        source_name=str(payload.get("source_name") or "未命名资料"),
        content=content,
        page_number=payload.get("page_number"),
        section=payload.get("section"),
        chunk_id=payload.get("chunk_id"),
        parent_id=payload.get("parent_id"),
        kind=payload.get("kind"),
        index_version=payload.get("index_version"),
        payload=payload,
    )
    item.scores[source] = float(score)
    item.ranks[source] = rank
    item.sources.append(source)
    return item
