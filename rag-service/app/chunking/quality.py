from __future__ import annotations

from collections import Counter
from typing import Any

from app.chunking.models import ChunkRecord
from app.chunking.tokens import count_tokens
from app.structure.elements import Element


def inspect_chunks(
    chunks: list[ChunkRecord],
    elements: list[Element],
    *,
    max_tokens: int,
) -> dict[str, Any]:
    indexable = [item for item in chunks if item.indexable]
    parents = [item for item in chunks if item.role == "parent"]
    issues: list[dict[str, Any]] = []

    empty = [item.chunk_id for item in indexable if not item.body.strip()]
    if empty:
        issues.append({"code": "empty_chunk", "count": len(empty), "chunk_ids": empty[:20]})

    bodies = [item.body.strip() for item in indexable]
    counts = Counter(bodies)
    duplicates = [body for body, count in counts.items() if body and count > 1]
    if duplicates:
        issues.append(
            {
                "code": "duplicate_chunk",
                "count": len(duplicates),
                "samples": [item[:120] for item in duplicates[:5]],
            }
        )

    oversized = [
        {"chunk_id": item.chunk_id, "tokens": item.token_count}
        for item in indexable
        if item.token_count > max_tokens * 1.2
    ]
    if oversized:
        issues.append({"code": "token_overflow", "count": len(oversized), "items": oversized[:20]})

    heading_texts = {item.text.strip() for item in elements if item.type == "heading" and item.text.strip()}
    covered_sections = {item.section for item in indexable if item.section}
    missing_heading_paths = []
    for heading in elements:
        if heading.type != "heading" or not heading.section_path:
            continue
        label = " / ".join(heading.section_path)
        # A heading is "lost" if it has body descendants but no chunk carries that path.
        has_body = any(
            element.section_path == heading.section_path and element.type != "heading" and element.text.strip()
            for element in elements
        )
        if has_body and label not in covered_sections:
            missing_heading_paths.append(label)
    if missing_heading_paths:
        issues.append(
            {
                "code": "heading_path_loss",
                "count": len(missing_heading_paths),
                "samples": missing_heading_paths[:10],
            }
        )

    table_elements = [item for item in elements if item.type == "table" and item.table_data]
    broken_tables = 0
    for table in table_elements:
        related = [item for item in indexable if item.kind == "table" and table.element_id in item.element_ids]
        if not related:
            # fallback: text containment
            related = [item for item in indexable if item.kind == "table" and table.text[:40] in item.body]
        if not related:
            broken_tables += 1
            continue
        if table.table_data and len(table.table_data) >= 2:
            header = table.table_data[0]
            if header and any(not all(col in item.body for col in header if col) for item in related):
                broken_tables += 1
    if broken_tables:
        issues.append({"code": "table_structure", "count": broken_tables})

    missing_meta = [
        item.chunk_id
        for item in indexable
        if not item.chunk_id or item.kind is None or item.token_count <= 0
    ]
    if missing_meta:
        issues.append({"code": "metadata_incomplete", "count": len(missing_meta), "chunk_ids": missing_meta[:20]})

    source_chars = sum(len(item.text) for item in elements if item.type != "heading" and item.text.strip())
    chunk_chars = sum(len(item.body) for item in indexable)
    coverage = round(chunk_chars / source_chars, 4) if source_chars else 1.0
    if source_chars and coverage < 0.7:
        issues.append({"code": "low_coverage", "coverage": coverage, "source_chars": source_chars, "chunk_chars": chunk_chars})

    orphan_children = [item.chunk_id for item in indexable if item.parent_id and item.parent_id not in {p.chunk_id for p in parents}]
    if orphan_children:
        issues.append({"code": "orphan_parent_link", "count": len(orphan_children), "chunk_ids": orphan_children[:20]})

    return {
        "ok": not issues,
        "issue_count": len(issues),
        "issues": issues,
        "stats": {
            "elements": len(elements),
            "headings": len(heading_texts),
            "chunks_total": len(chunks),
            "chunks_indexable": len(indexable),
            "chunks_parent": len(parents),
            "avg_tokens": round(sum(item.token_count for item in indexable) / len(indexable), 2) if indexable else 0,
            "max_tokens_observed": max((item.token_count for item in indexable), default=0),
            "coverage": coverage,
            "token_budget": max_tokens,
        },
    }


def records_from_dicts(raw: list[dict]) -> list[ChunkRecord]:
    records: list[ChunkRecord] = []
    for item in raw:
        body = str(item.get("body") or item.get("content") or "")
        records.append(
            ChunkRecord(
                body=body,
                kind=str(item.get("kind") or "paragraph"),
                section=item.get("section"),
                page_number=item.get("page_number") or item.get("page"),
                role=str(item.get("role") or "child"),
                chunk_id=str(item.get("chunk_id") or ""),
                parent_id=item.get("parent_id"),
                heading_path=list(item.get("heading_path") or []),
                element_ids=list(item.get("element_ids") or []),
                metadata=dict(item.get("metadata") or {}),
                token_count=int(item.get("token_count") or count_tokens(body)),
                indexable=bool(item.get("indexable", item.get("role", "child") != "parent")),
            )
        )
    return records
