from __future__ import annotations

import json
from pathlib import Path
from typing import Any

from app.config import settings
from app.retrieval.models import Candidate


def expand_with_parents(
    candidates: list[Candidate],
    *,
    max_parent_chars: int = 1800,
) -> list[Candidate]:
    """Replace child body with parent section text when available.

    Citation metadata stays on the child (chunk_id/page/section).
    """
    cache: dict[str, dict[str, Any]] = {}
    expanded: list[Candidate] = []
    for item in candidates:
        parent_id = item.parent_id
        document_id = item.document_id
        if not parent_id or not document_id:
            expanded.append(item)
            continue
        parents = _load_parents(document_id, cache)
        parent = parents.get(str(parent_id))
        if not parent:
            expanded.append(item)
            continue
        parent_body = str(parent.get("content") or "").strip()
        if not parent_body or parent_body == item.content:
            expanded.append(item)
            continue
        clone = Candidate(
            key=item.key,
            document_id=item.document_id,
            source_name=item.source_name,
            content=_clip(parent_body, max_parent_chars),
            page_number=item.page_number or parent.get("page"),
            section=item.section or parent.get("section"),
            chunk_id=item.chunk_id,
            parent_id=item.parent_id,
            kind=item.kind,
            index_version=item.index_version,
            payload=dict(item.payload),
            scores=dict(item.scores),
            ranks=dict(item.ranks),
            sources=list(item.sources),
            fused_score=item.fused_score,
            rerank_score=item.rerank_score,
        )
        clone.scores["parent_expanded"] = 1.0
        expanded.append(clone)
    return expanded


def _load_parents(document_id: str, cache: dict[str, dict[str, Any]]) -> dict[str, Any]:
    if document_id in cache:
        return cache[document_id]
    path = Path(settings.processed) / f"{document_id}.json"
    mapping: dict[str, Any] = {}
    if path.exists():
        try:
            preview = json.loads(path.read_text(encoding="utf-8"))
            for chunk in preview.get("chunks") or []:
                if chunk.get("role") != "parent":
                    continue
                chunk_id = str(chunk.get("chunkId") or chunk.get("chunk_id") or "")
                if not chunk_id:
                    continue
                mapping[chunk_id] = chunk
        except Exception:
            mapping = {}
    cache[document_id] = mapping
    return mapping


def _clip(text: str, limit: int) -> str:
    text = text.strip()
    if len(text) <= limit:
        return text
    window = text[:limit]
    cut = max(window.rfind("。"), window.rfind("\n"), window.rfind(". "))
    if cut >= limit // 2:
        return window[: cut + 1].strip()
    return window.rstrip() + "…"
