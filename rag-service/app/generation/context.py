from __future__ import annotations

import re
from typing import Any

_WS = re.compile(r"\s+")
_PUNCT = re.compile(r"[，。！？、；：,.!?;:\-—_（）()【】\[\]\"'“”‘’]")


def _norm(text: str) -> str:
    return _WS.sub("", _PUNCT.sub("", (text or "").strip().lower()))


def _token_set(text: str) -> set[str]:
    """Cheap overlap tokens for near-duplicate detection."""
    cleaned = _norm(text)
    if not cleaned:
        return set()
    tokens: set[str] = set()
    for match in re.finditer(r"[a-z0-9_]{3,}|[\u4e00-\u9fff]{1,}", cleaned):
        piece = match.group(0)
        if re.fullmatch(r"[\u4e00-\u9fff]+", piece):
            if len(piece) == 1:
                tokens.add(piece)
            else:
                tokens.update(piece[i : i + 2] for i in range(len(piece) - 1))
        else:
            tokens.add(piece)
    return tokens


def _jaccard(a: set[str], b: set[str]) -> float:
    if not a or not b:
        return 0.0
    inter = len(a & b)
    union = len(a | b)
    return inter / union if union else 0.0


def _theme_key(source: dict[str, Any]) -> str:
    section = str(source.get("section") or "").strip()
    if section:
        # Use top-level section path segment as theme.
        top = re.split(r"[/＞>｜|]", section)[0].strip()
        if top:
            return top
    name = str(source.get("source_name") or "未命名资料").strip()
    return name or "未命名资料"


def prepare_sources(
    sources: list[dict[str, Any]],
    *,
    near_dup_threshold: float = 0.92,
    max_sources: int = 12,
) -> dict[str, Any]:
    """Dedupe / theme-order retrieval hits for prompt assembly.

    Preserves original fields. Returns a new list used for both prompting and citations.
    Does not merge facts across documents into one chunk.
    """
    if not sources:
        return {"sources": [], "groups": [], "dropped": 0, "stats": {"input": 0, "output": 0}}

    kept: list[dict[str, Any]] = []
    kept_tokens: list[set[str]] = []
    dropped = 0

    for raw in sources:
        item = dict(raw)
        content = str(item.get("content") or "").strip()
        if not content:
            dropped += 1
            continue
        tokens = _token_set(content)
        is_dup = False
        for previous in kept_tokens:
            if _jaccard(tokens, previous) >= near_dup_threshold:
                is_dup = True
                break
            # Exact normalized equality
            if _norm(content) and any(_norm(str(k.get("content") or "")) == _norm(content) for k in kept):
                is_dup = True
                break
        if is_dup:
            dropped += 1
            continue
        kept.append(item)
        kept_tokens.append(tokens)

    # Theme-aware stable reorder: group by theme, keep relative score order within group.
    def sort_key(source: dict[str, Any]) -> float:
        return -float(source.get("score") or 0.0)

    themes: dict[str, list[dict[str, Any]]] = {}
    for item in sorted(kept, key=sort_key):
        themes.setdefault(_theme_key(item), []).append(item)

    ordered: list[dict[str, Any]] = []
    groups: list[dict[str, Any]] = []
    for theme, items in themes.items():
        start = len(ordered) + 1
        ordered.extend(items)
        end = len(ordered)
        groups.append(
            {
                "theme": theme,
                "indices": list(range(start, end + 1)),
                "document_ids": sorted(
                    {str(item.get("document_id") or "") for item in items if item.get("document_id")}
                ),
            }
        )

    if len(ordered) > max_sources:
        # Prefer highest-score items while preserving theme clustering as much as possible.
        ranked = sorted(enumerate(ordered), key=lambda pair: -float(pair[1].get("score") or 0.0))
        keep_idx = sorted(index for index, _ in ranked[:max_sources])
        ordered = [ordered[index] for index in keep_idx]
        # Rebuild groups for trimmed list.
        themes = {}
        for item in ordered:
            themes.setdefault(_theme_key(item), []).append(item)
        groups = []
        cursor = 1
        rebuilt: list[dict[str, Any]] = []
        for theme, items in themes.items():
            rebuilt.extend(items)
            groups.append(
                {
                    "theme": theme,
                    "indices": list(range(cursor, cursor + len(items))),
                    "document_ids": sorted(
                        {str(item.get("document_id") or "") for item in items if item.get("document_id")}
                    ),
                }
            )
            cursor += len(items)
        ordered = rebuilt

    return {
        "sources": ordered,
        "groups": groups,
        "dropped": dropped,
        "stats": {"input": len(sources), "output": len(ordered), "dropped": dropped},
    }


def format_grouped_sources(
    sources: list[dict[str, Any]],
    groups: list[dict[str, Any]],
    *,
    excerpt_chars: int,
    clip_fn,
) -> str:
    """Render sources with theme headers and stable [n] numbering."""
    if not sources:
        return ""
    by_index = {index: source for index, source in enumerate(sources, start=1)}
    if not groups:
        groups = [{"theme": "相关资料", "indices": list(range(1, len(sources) + 1))}]

    parts: list[str] = []
    seen: set[int] = set()
    for group in groups:
        theme = str(group.get("theme") or "相关资料")
        indices = [int(i) for i in (group.get("indices") or []) if int(i) in by_index]
        if not indices:
            continue
        parts.append(f"### 主题：{theme}")
        for index in indices:
            seen.add(index)
            source = by_index[index]
            location = str(source.get("source_name") or "未命名资料")
            page = source.get("page_number")
            if page:
                location += f" · 第 {page} 页"
            section = source.get("section")
            if section:
                location += f" · {section}"
            doc = source.get("document_id")
            chunk_id = source.get("chunk_id")
            header = f"[{index}] {location}"
            if chunk_id:
                header += f" · chunk={chunk_id}"
            elif doc:
                header += f" · doc={doc}"
            excerpt = clip_fn(str(source.get("content") or ""), excerpt_chars)
            parts.append(f"{header}\n{excerpt}")

    # Any leftover indices (safety)
    for index, source in by_index.items():
        if index in seen:
            continue
        location = str(source.get("source_name") or "未命名资料")
        excerpt = clip_fn(str(source.get("content") or ""), excerpt_chars)
        parts.append(f"[{index}] {location}\n{excerpt}")
    return "\n\n".join(parts)
