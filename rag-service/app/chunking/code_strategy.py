from __future__ import annotations

import re

from app.chunking.models import ChunkRecord
from app.chunking.tokens import count_tokens
from app.structure.elements import Element, section_label
from app.text_processing import normalize

FUNC_SPLIT = re.compile(
    r"(?m)^(def\s+\w+\s*\(|class\s+\w+\s*[:\(]|function\s+\w+\s*\(|export\s+(?:async\s+)?function\s+\w+)"
)


def chunk_code(element: Element, *, max_tokens: int, overlap_tokens: int) -> list[ChunkRecord]:
    body = normalize(element.text)
    if not body:
        return []
    path = section_label(element.section_path)
    heading_path = list(element.section_path)
    element_ids = [element.element_id] if element.element_id else []

    if count_tokens(body) <= max_tokens:
        return [
            ChunkRecord(
                body=body,
                kind="code",
                section=path,
                page_number=element.page,
                heading_path=heading_path,
                element_ids=element_ids,
                metadata={"strategy": "code_whole"},
            )
        ]

    parts = _split_units(body)
    chunks: list[ChunkRecord] = []
    buffer: list[str] = []
    buffer_tokens = 0

    def flush() -> None:
        nonlocal buffer, buffer_tokens
        if not buffer:
            return
        text = "\n\n".join(buffer).strip()
        chunks.append(
            ChunkRecord(
                body=text,
                kind="code",
                section=path,
                page_number=element.page,
                heading_path=heading_path,
                element_ids=element_ids,
                metadata={"strategy": "code_units"},
            )
        )
        if overlap_tokens > 0 and buffer:
            # Keep trailing unit as soft overlap when possible.
            tail = buffer[-1]
            buffer = [tail] if count_tokens(tail) <= overlap_tokens else []
            buffer_tokens = count_tokens("\n\n".join(buffer)) if buffer else 0
        else:
            buffer = []
            buffer_tokens = 0

    for part in parts:
        part_tokens = count_tokens(part)
        if part_tokens > max_tokens:
            flush()
            for piece in _hard_split(part, max_tokens, overlap_tokens):
                chunks.append(
                    ChunkRecord(
                        body=piece,
                        kind="code",
                        section=path,
                        page_number=element.page,
                        heading_path=heading_path,
                        element_ids=element_ids,
                        metadata={"strategy": "code_hard_split"},
                    )
                )
            continue
        if buffer and buffer_tokens + part_tokens > max_tokens:
            flush()
        buffer.append(part)
        buffer_tokens = count_tokens("\n\n".join(buffer))
    flush()
    return chunks


def _split_units(body: str) -> list[str]:
    matches = list(FUNC_SPLIT.finditer(body))
    if len(matches) < 2:
        # Fallback: blank-line separated blocks, keep fences intact.
        blocks = re.split(r"\n{2,}", body)
        return [block.strip() for block in blocks if block.strip()]
    units: list[str] = []
    if matches[0].start() > 0:
        preface = body[: matches[0].start()].strip()
        if preface:
            units.append(preface)
    for index, match in enumerate(matches):
        end = matches[index + 1].start() if index + 1 < len(matches) else len(body)
        units.append(body[match.start() : end].strip())
    return [unit for unit in units if unit]


def _hard_split(text: str, max_tokens: int, overlap_tokens: int) -> list[str]:
    lines = text.splitlines()
    pieces: list[str] = []
    buffer: list[str] = []
    while lines or buffer:
        while lines:
            trial = "\n".join([*buffer, lines[0]])
            if buffer and count_tokens(trial) > max_tokens:
                break
            buffer.append(lines.pop(0))
            if count_tokens("\n".join(buffer)) >= max_tokens:
                break
        if not buffer:
            buffer.append(lines.pop(0))
        pieces.append("\n".join(buffer).strip())
        if not lines:
            break
        if overlap_tokens > 0:
            keep: list[str] = []
            for line in reversed(buffer):
                keep.insert(0, line)
                if count_tokens("\n".join(keep)) >= overlap_tokens:
                    break
            buffer = keep
        else:
            buffer = []
    return [piece for piece in pieces if piece]
