from __future__ import annotations

import re


_WORD = re.compile(r"[A-Za-z0-9]+(?:['-][A-Za-z0-9]+)?|[^\s]", re.UNICODE)


def count_tokens(text: str) -> int:
    """Approximate token count without a hard dependency on tiktoken/transformers.

    Heuristic tuned for mixed Chinese/English RAG text:
    - CJK ideograph ≈ 1 token
    - Latin word ≈ 1 token
    - punctuation / other symbols ≈ 1 token
    """
    if not text:
        return 0
    total = 0
    for match in _WORD.finditer(text):
        piece = match.group(0)
        if re.fullmatch(r"[\u4e00-\u9fff]+", piece):
            total += len(piece)
        else:
            total += 1
    return max(total, 1 if text.strip() else 0)


def trim_to_tokens(text: str, limit: int) -> str:
    if count_tokens(text) <= limit:
        return text
    # Binary-search character cut for speed.
    low, high = 0, len(text)
    best = ""
    while low <= high:
        mid = (low + high) // 2
        candidate = text[:mid].rstrip()
        if count_tokens(candidate) <= limit:
            best = candidate
            low = mid + 1
        else:
            high = mid - 1
    return best
