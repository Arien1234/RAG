import re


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
            split_at = max(cleaned.rfind("\n", start + size // 2, end), cleaned.rfind("。", start + size // 2, end))
            if split_at > start:
                end = split_at + 1
        piece = cleaned[start:end].strip()
        if piece:
            chunks.append(piece)
        if end >= len(cleaned):
            break
        next_start = end - overlap
        start = next_start if next_start > start else end
    return chunks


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
