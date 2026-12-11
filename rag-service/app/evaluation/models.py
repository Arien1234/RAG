from __future__ import annotations

from dataclasses import asdict, dataclass, field
from typing import Any


CATEGORIES = (
    "single_fact",
    "cross_section",
    "cross_document",
    "keyword_exact",
    "table_query",
    "numeric_query",
    "long_document",
    "no_answer",
    "ambiguous",
    "multi_turn",
)


@dataclass
class EvalCase:
    id: str
    category: str
    question: str
    gold_chunk_ids: list[str] = field(default_factory=list)
    gold_document_ids: list[str] = field(default_factory=list)
    gold_answer: str = ""
    expect_refuse: bool = False
    history: list[dict[str, str]] = field(default_factory=list)
    notes: str = ""
    # Optional offline predictions for unit tests / recorded runs
    predicted_chunk_ids: list[str] = field(default_factory=list)
    predicted_document_ids: list[str] = field(default_factory=list)
    predicted_answer: str = ""
    predicted_contexts: list[str] = field(default_factory=list)

    @classmethod
    def from_dict(cls, raw: dict[str, Any]) -> "EvalCase":
        return cls(
            id=str(raw.get("id") or ""),
            category=str(raw.get("category") or "single_fact"),
            question=str(raw.get("question") or "").strip(),
            gold_chunk_ids=[str(x) for x in (raw.get("gold_chunk_ids") or [])],
            gold_document_ids=[str(x) for x in (raw.get("gold_document_ids") or [])],
            gold_answer=str(raw.get("gold_answer") or ""),
            expect_refuse=bool(raw.get("expect_refuse", False)),
            history=list(raw.get("history") or []),
            notes=str(raw.get("notes") or ""),
            predicted_chunk_ids=[str(x) for x in (raw.get("predicted_chunk_ids") or [])],
            predicted_document_ids=[str(x) for x in (raw.get("predicted_document_ids") or [])],
            predicted_answer=str(raw.get("predicted_answer") or ""),
            predicted_contexts=[str(x) for x in (raw.get("predicted_contexts") or [])],
        )

    def to_dict(self) -> dict[str, Any]:
        return asdict(self)


@dataclass
class StrategyConfig:
    name: str
    mode: str = "hybrid"  # dense | bm25 | hybrid
    retrieval_top_k: int = 6
    rerank_top_k: int = 3
    use_reranker: bool = True
    expand_parents: bool = True

    @classmethod
    def from_dict(cls, raw: dict[str, Any]) -> "StrategyConfig":
        return cls(
            name=str(raw.get("name") or "hybrid"),
            mode=str(raw.get("mode") or "hybrid"),
            retrieval_top_k=int(raw.get("retrieval_top_k") or 6),
            rerank_top_k=int(raw.get("rerank_top_k") or 3),
            use_reranker=bool(raw.get("use_reranker", True)),
            expand_parents=bool(raw.get("expand_parents", True)),
        )

    def to_dict(self) -> dict[str, Any]:
        return asdict(self)


@dataclass
class EvalDataset:
    name: str
    version: str
    description: str = ""
    cases: list[EvalCase] = field(default_factory=list)

    @classmethod
    def from_dict(cls, raw: dict[str, Any]) -> "EvalDataset":
        return cls(
            name=str(raw.get("name") or "unnamed"),
            version=str(raw.get("version") or "0"),
            description=str(raw.get("description") or ""),
            cases=[EvalCase.from_dict(item) for item in (raw.get("cases") or [])],
        )

    def to_dict(self) -> dict[str, Any]:
        return {
            "name": self.name,
            "version": self.version,
            "description": self.description,
            "cases": [case.to_dict() for case in self.cases],
        }
