from __future__ import annotations

from app.retrieval.models import Candidate


def reciprocal_rank_fusion(
    ranked_lists: dict[str, list[Candidate]],
    *,
    k: int = 60,
) -> list[Candidate]:
    """RRF: score = sum 1/(k + rank) across retrievers. Rank is 1-based."""
    merged: dict[str, Candidate] = {}
    for source, items in ranked_lists.items():
        for rank, item in enumerate(items, start=1):
            current = merged.get(item.key)
            if current is None:
                current = Candidate(
                    key=item.key,
                    document_id=item.document_id,
                    source_name=item.source_name,
                    content=item.content,
                    page_number=item.page_number,
                    section=item.section,
                    chunk_id=item.chunk_id,
                    parent_id=item.parent_id,
                    kind=item.kind,
                    index_version=item.index_version,
                    payload=dict(item.payload),
                )
                merged[item.key] = current
            contribution = 1.0 / (k + rank)
            current.fused_score += contribution
            current.scores[f"rrf:{source}"] = contribution
            current.ranks[source] = rank
            if source not in current.sources:
                current.sources.append(source)
            # Prefer richer metadata/content if missing.
            if not current.content and item.content:
                current.content = item.content
            if item.scores:
                for key, value in item.scores.items():
                    current.scores.setdefault(key, value)
    ranked = sorted(merged.values(), key=lambda item: item.fused_score, reverse=True)
    return ranked
