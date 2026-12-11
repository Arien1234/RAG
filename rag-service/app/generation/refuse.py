from __future__ import annotations

from typing import Any

from app.generation.prompt import REFUSE_NO_SOURCES


def should_refuse(
    sources: list[dict[str, Any]],
    *,
    min_source_score: float = 0.0,
) -> tuple[bool, str]:
    """Decide whether to skip LLM and return a grounded refuse message."""
    if not sources:
        return True, REFUSE_NO_SOURCES
    if min_source_score <= 0:
        return False, ""
    top = max(float(item.get("score") or 0.0) for item in sources)
    if top < min_source_score:
        return (
            True,
            "检索到的资料与问题相关度不足，无法给出有依据的回答。请换个问法，或补充更相关的文档后再试。",
        )
    return False, ""
