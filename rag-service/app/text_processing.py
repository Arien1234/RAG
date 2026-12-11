import re


BREAKS = ("\n\n", "\n", "。", "！", "？", "；", ".", "!", "?", ";", "，", ",")


def normalize(text: str) -> str:
    text = text.replace("\x00", " ")
    text = text.replace("\r\n", "\n").replace("\r", "\n")
    text = re.sub(r"[ \t]+\n", "\n", text)
    text = re.sub(r"\n{3,}", "\n\n", text)
    return text.strip()


def chunk_text(text: str, size: int, overlap: int) -> list[str]:
    cleaned = normalize(text)
    if not cleaned:
        return []
    if len(cleaned) <= size:
        return [cleaned]

    chunks: list[str] = []
    start = 0
    while start < len(cleaned):
        end = min(len(cleaned), start + size)
        if end < len(cleaned):
            window_start = start + max(size // 3, size - 180)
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
        next_start = end - overlap
        start = next_start if next_start > start else end
    return _merge_tiny(chunks, size)


def _merge_tiny(chunks: list[str], size: int) -> list[str]:
    if len(chunks) < 2:
        return chunks
    merged: list[str] = []
    threshold = max(80, size // 4)
    for piece in chunks:
        if merged and len(piece) < threshold and len(merged[-1]) + len(piece) + 2 <= size:
            merged[-1] = f"{merged[-1]}\n\n{piece}".strip()
        else:
            merged.append(piece)
    return merged


def tokens(text: str) -> set[str]:
    lowered = text.lower()
    words = re.findall(r"[a-z0-9]{2,}", lowered)
    chars = re.findall(r"[\u4e00-\u9fff]", lowered)
    bigrams = [chars[index] + chars[index + 1] for index in range(len(chars) - 1)]
    return set(words + chars + bigrams)


def keyword_score(query: str, content: str) -> float:
    query_tokens = tokens(query)
    if not query_tokens:
        return 0
    content_tokens = tokens(content)
    overlap = len(query_tokens & content_tokens)
    return overlap / len(query_tokens)
