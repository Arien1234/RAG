from __future__ import annotations

from typing import Any

from app.chunking.models import ChunkRecord
from app.chunking.semantic.async_embed import make_sync_embed_fn
from app.chunking.semantic.recursive import DEFAULT_SEPARATORS, recursive_character_split
from app.chunking.semantic.splitter import SemanticConfig, SemanticSplitter, should_trigger_semantic
from app.chunking.tokens import count_tokens
from app.config import settings
from app.embedding.base import EmbeddingProvider
from app.structure.elements import Element, section_label
from app.text_processing import normalize

# Align soft-cut marks with recursive separator priority (exclude hard "" fallback).
BREAKS = tuple(sep for sep in DEFAULT_SEPARATORS if sep)


def pack_text_units(
    units: list[str],
    *,
    max_tokens: int,
    overlap_tokens: int,
) -> list[str]:
    packed: list[str] = []
    buffer: list[str] = []
    buffer_tokens = 0
    for unit in units:
        unit = normalize(unit)
        if not unit:
            continue
        unit_tokens = count_tokens(unit)
        if unit_tokens > max_tokens:
            if buffer:
                packed.append("\n\n".join(buffer))
                buffer = []
                buffer_tokens = 0
            packed.extend(split_by_tokens(unit, max_tokens, overlap_tokens))
            continue
        extra = unit_tokens + (1 if buffer else 0)
        if buffer and buffer_tokens + extra > max_tokens:
            packed.append("\n\n".join(buffer))
            # soft overlap: keep last short unit when it fits overlap budget
            if overlap_tokens > 0 and count_tokens(buffer[-1]) <= overlap_tokens:
                buffer = [buffer[-1], unit]
                buffer_tokens = count_tokens("\n\n".join(buffer))
            else:
                buffer = [unit]
                buffer_tokens = unit_tokens
        else:
            buffer.append(unit)
            buffer_tokens += extra
    if buffer:
        packed.append("\n\n".join(buffer))
    return coalesce_short(packed, max_tokens)


def split_by_tokens(text: str, max_tokens: int, overlap_tokens: int) -> list[str]:
    cleaned = normalize(text)
    if not cleaned:
        return []
    if count_tokens(cleaned) <= max_tokens:
        return [cleaned]

    # Prefer LangChain-style recursive separators. For mixed CJK text our token
    # heuristic is roughly 1 token ≈ 1 char, so max_tokens is a safe char budget.
    recursive_pieces = recursive_character_split(
        cleaned,
        max_length=max(1, max_tokens),
        overlap=max(0, overlap_tokens),
    )
    chunks: list[str] = []
    for piece in recursive_pieces:
        if count_tokens(piece) <= max_tokens:
            chunks.append(piece)
        else:
            chunks.extend(_token_walk_split(piece, max_tokens=max_tokens, overlap_tokens=overlap_tokens))
    return coalesce_short(chunks, max_tokens)


def _token_walk_split(text: str, *, max_tokens: int, overlap_tokens: int) -> list[str]:
    """Fallback when a recursive piece still exceeds the token budget."""
    cleaned = text
    chunks: list[str] = []
    start = 0
    while start < len(cleaned):
        low, high = start + 1, len(cleaned)
        best = start + 1
        while low <= high:
            mid = (low + high) // 2
            if count_tokens(cleaned[start:mid]) <= max_tokens:
                best = mid
                low = mid + 1
            else:
                high = mid - 1
        end = best
        if end < len(cleaned):
            window_start = start + max(1, (end - start) // 3)
            split_at = -1
            for mark in BREAKS:
                found = cleaned.rfind(mark, window_start, end)
                if found > start:
                    split_at = max(split_at, found + len(mark) - 1)
            if split_at > start:
                end = split_at + 1
        piece = cleaned[start:end].strip()
        if piece:
            chunks.append(piece)
        if end >= len(cleaned):
            break
        overlap_chars = max(0, min(end - start - 1, overlap_tokens * 2))
        next_start = max(start + 1, end - overlap_chars)
        start = next_start
    return chunks


def coalesce_short(chunks: list[str], max_tokens: int) -> list[str]:
    if len(chunks) < 2:
        return chunks
    merged: list[str] = []
    threshold = max(40, max_tokens // 5)
    for piece in chunks:
        if (
            merged
            and count_tokens(piece) < threshold
            and count_tokens(merged[-1]) + count_tokens(piece) + 1 <= max_tokens
        ):
            merged[-1] = f"{merged[-1]}\n\n{piece}".strip()
        else:
            merged.append(piece)
    return merged


def records_from_group(
    group: list[Element],
    *,
    max_tokens: int,
    overlap_tokens: int,
    embedder: EmbeddingProvider | None = None,
    semantic_stats: list[dict[str, Any]] | None = None,
) -> list[ChunkRecord]:
    kind = group[0].type if len({item.type for item in group}) == 1 else "paragraph"
    path = section_label(group[0].section_path)
    heading_path = list(group[0].section_path)
    page = next((item.page for item in group if item.page), None)
    element_ids = [item.element_id for item in group if item.element_id]
    units = [normalize(item.text) for item in group if item.text.strip()]
    joined = "\n\n".join(units)

    # Lists: keep structure unless over-length continuous narrative triggers semantic.
    if kind == "list" and len(joined) < SemanticConfig.from_settings().min_text_length:
        pieces = pack_text_units(units, max_tokens=max_tokens, overlap_tokens=overlap_tokens)
        return [
            _structural_record(
                piece,
                kind=kind,
                path=path,
                page=page,
                heading_path=heading_path,
                element_ids=element_ids,
                method="structural",
            )
            for piece in pieces
        ]

    if (
        embedder is not None
        and settings.semantic_chunking_enabled
        and should_trigger_semantic(joined, kind=kind if kind != "list" else "paragraph")
    ):
        try:
            splitter = SemanticSplitter(
                embed_fn=make_sync_embed_fn(embedder),
                model_name=embedder.get_model_name(),
                index_version=embedder.get_index_version(),
            )
            result = splitter.split(joined, kind=kind if kind in {"paragraph", "list", "image", "caption"} else "paragraph")
            if semantic_stats is not None:
                semantic_stats.append(result.stats)
            if result.stats.get("triggered") and result.chunks:
                records: list[ChunkRecord] = []
                for item in result.chunks:
                    if not item.text.strip():
                        continue
                    meta = {
                        "strategy": "semantic" if item.chunking_method == "semantic" else item.chunking_method,
                        "chunking_method": item.chunking_method,
                        "semantic_group_id": item.group_id,
                        "sentence_start": item.sentence_start,
                        "sentence_end": item.sentence_end,
                        "start_char": item.start_char,
                        "end_char": item.end_char,
                        "heading_path": heading_path,
                        **(item.metadata or {}),
                    }
                    if "semantic_boundary_score" in meta:
                        try:
                            meta["semantic_boundary_score"] = float(meta["semantic_boundary_score"])
                        except (TypeError, ValueError):
                            meta.pop("semantic_boundary_score", None)
                    records.append(
                        ChunkRecord(
                            body=item.text,
                            kind=kind,
                            section=path,
                            page_number=page,
                            heading_path=heading_path,
                            element_ids=element_ids,
                            metadata=meta,
                        )
                    )
                if records:
                    return records
        except Exception as error:  # noqa: BLE001 — fall back to structural packing
            if semantic_stats is not None:
                semantic_stats.append({"triggered": False, "error": str(error)[:300]})

    pieces = pack_text_units(units, max_tokens=max_tokens, overlap_tokens=overlap_tokens)
    return [
        _structural_record(
            piece,
            kind=kind,
            path=path,
            page=page,
            heading_path=heading_path,
            element_ids=element_ids,
            method="structural",
        )
        for piece in pieces
    ]


def _structural_record(
    piece: str,
    *,
    kind: str,
    path: str | None,
    page: int | None,
    heading_path: list[str],
    element_ids: list[str],
    method: str,
) -> ChunkRecord:
    return ChunkRecord(
        body=piece,
        kind=kind,
        section=path,
        page_number=page,
        heading_path=heading_path,
        element_ids=element_ids,
        metadata={"strategy": "text_pack", "chunking_method": method},
    )
