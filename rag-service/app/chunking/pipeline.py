from __future__ import annotations

from pathlib import Path
from typing import Any

from app.chunking.code_strategy import chunk_code
from app.chunking.hybrid_docling import chunk_with_docling_hybrid
from app.chunking.models import ChunkRecord
from app.chunking.parent_child import attach_parents
from app.chunking.quality import inspect_chunks
from app.chunking.table_strategy import chunk_table
from app.chunking.text_strategy import records_from_group
from app.chunking.tokens import count_tokens
from app.config import settings
from app.embedding.base import EmbeddingProvider
from app.structure.elements import Element


MERGEABLE = {"paragraph", "list", "image", "caption"}


def build_chunks(
    elements: list[Element],
    size: int,
    overlap: int,
    *,
    source_path: str | Path | None = None,
    enable_parent_child: bool = True,
    strategy: str | None = None,
    embedder: EmbeddingProvider | None = None,
) -> list[dict]:
    """Backward-compatible entry used by ingest.

    Returns ingest piece dicts. Parents are included with indexable=False.
    """
    result = chunk_document(
        elements,
        child_tokens=size,
        overlap_tokens=overlap,
        source_path=source_path,
        enable_parent_child=enable_parent_child,
        strategy=strategy,
        embedder=embedder,
    )
    return [item.as_ingest_piece() for item in result["chunks"]]


def chunk_document(
    elements: list[Element],
    *,
    child_tokens: int,
    overlap_tokens: int,
    parent_tokens: int | None = None,
    source_path: str | Path | None = None,
    enable_parent_child: bool = True,
    strategy: str | None = None,
    embedder: EmbeddingProvider | None = None,
) -> dict[str, Any]:
    chosen = (strategy or settings.chunk_strategy or "structure").lower()
    parent_budget = parent_tokens or max(child_tokens * 3, 900)
    semantic_stats: list[dict[str, Any]] = []

    children: list[ChunkRecord] = []
    if chosen in {"hybrid", "docling"} and source_path:
        hybrid = chunk_with_docling_hybrid(Path(source_path), max_tokens=child_tokens)
        if hybrid:
            children = hybrid
    if not children:
        children = structure_aware_children(
            elements,
            child_tokens=child_tokens,
            overlap_tokens=overlap_tokens,
            embedder=embedder,
            semantic_stats=semantic_stats,
        )

    parents: list[ChunkRecord] = []
    if enable_parent_child:
        parents, children = attach_parents(children, elements, parent_max_tokens=parent_budget)

    all_chunks = [*parents, *children]
    quality = inspect_chunks(all_chunks, elements, max_tokens=child_tokens)
    semantic_triggered = any(item.get("triggered") for item in semantic_stats)
    strategy_name = (
        "docling_hybrid"
        if chosen in {"hybrid", "docling"}
        and any(item.metadata.get("strategy") == "docling_hybrid" for item in children)
        else ("structure_semantic_parent_child" if semantic_triggered else "structure_parent_child")
    )
    return {
        "chunks": all_chunks,
        "parents": parents,
        "children": children,
        "quality": quality,
        "strategy": strategy_name,
        "semantic_stats": semantic_stats,
        "params": {
            "child_tokens": child_tokens,
            "overlap_tokens": overlap_tokens,
            "parent_tokens": parent_budget,
            "enable_parent_child": enable_parent_child,
            "semantic_chunking_enabled": settings.semantic_chunking_enabled,
        },
    }


def structure_aware_children(
    elements: list[Element],
    *,
    child_tokens: int,
    overlap_tokens: int,
    embedder: EmbeddingProvider | None = None,
    semantic_stats: list[dict[str, Any]] | None = None,
) -> list[ChunkRecord]:
    groups: list[list[Element]] = []
    current: list[Element] = []

    def push_group() -> None:
        nonlocal current
        if current:
            groups.append(current)
            current = []

    for element in elements:
        if element.type == "heading" or not element.text.strip():
            continue
        if element.type not in MERGEABLE:
            push_group()
            groups.append([element])
            continue
        if current and (
            current[0].section_path != element.section_path or current[0].page != element.page
        ):
            push_group()
        current.append(element)
    push_group()

    children: list[ChunkRecord] = []
    for group in groups:
        head = group[0]
        if head.type == "table":
            table_chunks = chunk_table(head, max_tokens=max(child_tokens, 240), overlap_rows=1)
            for item in table_chunks:
                item.metadata.setdefault("chunking_method", "table")
            children.extend(table_chunks)
            continue
        if head.type == "code":
            code_chunks = chunk_code(
                head,
                max_tokens=max(child_tokens, 280),
                overlap_tokens=max(20, overlap_tokens // 2),
            )
            for item in code_chunks:
                item.metadata.setdefault("chunking_method", "code")
            children.extend(code_chunks)
            continue
        children.extend(
            records_from_group(
                group,
                max_tokens=child_tokens,
                overlap_tokens=overlap_tokens,
                embedder=embedder,
                semantic_stats=semantic_stats,
            )
        )
    return children


def summarize_chunk_preview(chunks: list[ChunkRecord]) -> list[dict[str, Any]]:
    return [
        {
            "index": index,
            "chunkId": item.chunk_id,
            "parentId": item.parent_id,
            "role": item.role,
            "section": item.section,
            "page": item.page_number,
            "kind": item.kind,
            "tokens": item.token_count or count_tokens(item.body),
            "indexable": item.indexable,
            "content": item.body,
            "headingPath": item.heading_path,
            "elementIds": item.element_ids,
            "metadata": item.metadata,
        }
        for index, item in enumerate(chunks)
    ]
