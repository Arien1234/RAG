from __future__ import annotations

# LangChain RecursiveCharacterTextSplitter-inspired priority (CJK-aware).
# Keep empty string last as hard character fallback.
DEFAULT_SEPARATORS = [
    "\n\n",  # paragraph / blank-line boundary
    "\n",  # line boundary
    "。",
    "！",
    "？",
    ".",
    "!",
    "?",
    "；",
    ";",
    "，",
    ",",
    " ",
    "",
]


def recursive_character_split(
    text: str,
    *,
    max_length: int = 700,
    overlap: int = 100,
    separators: list[str] | None = None,
) -> list[str]:
    """Split text under a character budget using recursive separators.

    Inspired by LangChain ``RecursiveCharacterTextSplitter``:
    prefer larger semantic units; only descend the separator list when a piece
    still exceeds ``max_length``. Overlap is applied between adjacent final chunks.
    """
    cleaned = (text or "").strip()
    if not cleaned:
        return []
    if max_length <= 0:
        return [cleaned]
    if len(cleaned) <= max_length:
        return [cleaned]

    seps = list(separators) if separators is not None else list(DEFAULT_SEPARATORS)
    if not seps or seps[-1] != "":
        seps = [*seps, ""]
    pieces = _split_text(cleaned, separators=seps, max_length=max_length)
    return _apply_overlap(pieces, max_length=max_length, overlap=max(0, overlap))


def _split_text(text: str, *, separators: list[str], max_length: int) -> list[str]:
    if len(text) <= max_length:
        return [text] if text else []

    separator = separators[0]
    next_seps = separators[1:] if len(separators) > 1 else [""]

    if separator == "":
        return _hard_cut(text, max_length=max_length)

    # Keep separator attached to the left piece when it is a punctuation mark.
    raw_parts = text.split(separator)
    if len(raw_parts) == 1:
        return _split_text(text, separators=next_seps, max_length=max_length)

    parts: list[str] = []
    for index, part in enumerate(raw_parts):
        if index < len(raw_parts) - 1:
            parts.append(f"{part}{separator}")
        elif part:
            parts.append(part)

    return _merge_splits(parts, separator=separator, max_length=max_length, next_seps=next_seps)


def _merge_splits(
    splits: list[str],
    *,
    separator: str,
    max_length: int,
    next_seps: list[str],
) -> list[str]:
    chunks: list[str] = []
    current = ""
    for piece in splits:
        if not piece:
            continue
        candidate = f"{current}{piece}" if current else piece
        if len(candidate) <= max_length:
            current = candidate
            continue
        if current.strip():
            chunks.append(current)
        if len(piece) > max_length:
            chunks.extend(_split_text(piece, separators=next_seps, max_length=max_length))
            current = ""
        else:
            current = piece
    if current.strip():
        chunks.append(current)
    return [c for c in chunks if c.strip()]


def _hard_cut(text: str, *, max_length: int) -> list[str]:
    chunks: list[str] = []
    start = 0
    n = len(text)
    while start < n:
        end = min(n, start + max_length)
        piece = text[start:end]
        if piece.strip():
            chunks.append(piece)
        if end >= n:
            break
        start = end
    return chunks


def _apply_overlap(chunks: list[str], *, max_length: int, overlap: int) -> list[str]:
    cleaned = [c.strip() for c in chunks if c and c.strip()]
    if overlap <= 0 or len(cleaned) <= 1:
        return cleaned

    overlapped: list[str] = [cleaned[0]]
    for piece in cleaned[1:]:
        prev = overlapped[-1]
        if piece.startswith(prev[-min(len(prev), overlap) :]):
            overlapped.append(piece)
            continue
        tail = prev[-overlap:] if len(prev) > overlap else prev
        merged = f"{tail}{piece}"
        # Cap growth so overlap cannot explode past budget by much.
        if len(merged) > max_length + overlap:
            overlapped.append(piece)
        else:
            overlapped.append(merged)
    return overlapped
