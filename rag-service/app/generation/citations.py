from __future__ import annotations

import re
from typing import Any

CITE_RE = re.compile(r"\[(\d+)\]")
LATIN_RE = re.compile(r"[A-Za-z0-9_]{3,}")
CJK_RE = re.compile(r"[\u4e00-\u9fff]+")


def extract_citation_indices(answer: str) -> list[int]:
    seen: list[int] = []
    for match in CITE_RE.finditer(answer or ""):
        value = int(match.group(1))
        if value not in seen:
            seen.append(value)
    return seen


def _tokens(text: str) -> set[str]:
    """Latin words + CJK character bigrams for overlap checks."""
    tokens: set[str] = {item.lower() for item in LATIN_RE.findall(text or "")}
    for block in CJK_RE.findall(text or ""):
        if len(block) == 1:
            tokens.add(block)
            continue
        for index in range(len(block) - 1):
            tokens.add(block[index : index + 2])
    return tokens


def _claim_windows(answer: str) -> list[tuple[int, str]]:
    """Map each citation to a nearby claim window (sentence before the marker)."""
    windows: list[tuple[int, str]] = []
    for match in CITE_RE.finditer(answer or ""):
        index = int(match.group(1))
        start = max(0, match.start() - 120)
        chunk = answer[start : match.start()].strip()
        for sep in ("。", "！", "？", "\n", ".", "!", "?"):
            pos = chunk.rfind(sep)
            if pos >= 0:
                chunk = chunk[pos + 1 :].strip()
        windows.append((index, chunk or answer[max(0, match.start() - 40) : match.start()]))
    return windows


def validate_citations(
    answer: str,
    sources: list[dict[str, Any]],
    *,
    require_overlap: bool = True,
    min_overlap_tokens: int = 1,
) -> dict[str, Any]:
    """Validate [n] markers against retrieved sources and map to original excerpts."""
    total = len(sources)
    indices = extract_citation_indices(answer)
    valid: list[dict[str, Any]] = []
    invalid: list[int] = []
    weak: list[int] = []

    for index in indices:
        if index < 1 or index > total:
            invalid.append(index)
            continue
        source = sources[index - 1]
        valid.append(
            {
                "index": index,
                "document_id": source.get("document_id") or "",
                "source_name": source.get("source_name") or "未命名资料",
                "page_number": source.get("page_number"),
                "section": source.get("section"),
                "chunk_id": source.get("chunk_id"),
                "content": source.get("content") or "",
                "score": source.get("score"),
            }
        )

    if require_overlap and valid:
        windows = _claim_windows(answer)
        by_index: dict[int, list[str]] = {}
        for index, claim in windows:
            by_index.setdefault(index, []).append(claim)
        for item in valid:
            index = int(item["index"])
            source_tokens = _tokens(str(item.get("content") or ""))
            claims = by_index.get(index) or [""]
            ok = False
            for claim in claims:
                claim_tokens = _tokens(claim)
                if not claim_tokens:
                    ok = True
                    break
                if not source_tokens:
                    continue
                overlap = len(claim_tokens & source_tokens)
                if overlap >= min_overlap_tokens:
                    ok = True
                    break
            if not ok:
                weak.append(index)

    grounded = bool(valid) and not invalid
    # Answers that explicitly refuse need no citations
    refuse_like = any(
        marker in (answer or "")
        for marker in ("不足以回答", "没有找到", "无法给出有依据", "资料不足", "无法回答")
    )
    if refuse_like and not indices:
        grounded = True

    return {
        "cited_indices": indices,
        "citations": valid,
        "invalid_indices": invalid,
        "weak_indices": sorted(set(weak)),
        "grounded": grounded and not weak,
        "mapped": [
            {
                "index": item["index"],
                "document_id": item["document_id"],
                "source_name": item["source_name"],
                "page_number": item["page_number"],
                "section": item["section"],
                "chunk_id": item["chunk_id"],
                "excerpt": (item["content"] or "")[:240],
            }
            for item in valid
        ],
    }


def strip_invalid_citations(answer: str, invalid_indices: list[int]) -> str:
    if not invalid_indices:
        return answer
    bad = set(invalid_indices)

    def repl(match: re.Match[str]) -> str:
        return "" if int(match.group(1)) in bad else match.group(0)

    cleaned = CITE_RE.sub(repl, answer or "")
    return re.sub(r"[ \t]{2,}", " ", cleaned).strip()
