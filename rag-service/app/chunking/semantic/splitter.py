from __future__ import annotations

import logging
import time
import uuid
from collections.abc import Callable
from dataclasses import dataclass, field
from typing import Any

from app.chunking.semantic.embed_cache import VersionedEmbedCache
from app.chunking.semantic.math_utils import breakpoint_threshold, cosine_distance
from app.chunking.semantic.recursive import recursive_character_split
from app.chunking.semantic.sentence_splitter import Sentence, SentenceSplitter
from app.config import settings

logger = logging.getLogger(__name__)

EmbedFn = Callable[[list[str]], list[list[float]]]


@dataclass
class SemanticChunk:
    text: str
    start_char: int
    end_char: int
    sentence_start: int
    sentence_end: int
    group_id: str
    chunking_method: str = "semantic"
    metadata: dict[str, Any] = field(default_factory=dict)


@dataclass
class SemanticSplitResult:
    chunks: list[SemanticChunk]
    stats: dict[str, Any]


@dataclass
class SemanticConfig:
    enabled: bool = True
    min_text_length: int = 700
    min_sentences: int = 4
    buffer_size: int = 1
    breakpoint_method: str = "percentile"
    breakpoint_percentile: float = 95.0
    breakpoint_std_amount: float = 3.0
    breakpoint_iqr_amount: float = 1.5
    min_chunk_length: int = 200
    max_chunk_length: int = 700
    overlap: int = 0
    embed_batch_size: int = 8
    recursive_overlap: int = 100

    @classmethod
    def from_settings(cls) -> "SemanticConfig":
        return cls(
            enabled=bool(settings.semantic_chunking_enabled),
            min_text_length=int(settings.semantic_min_text_length),
            min_sentences=int(settings.semantic_min_sentences),
            buffer_size=max(0, int(settings.semantic_buffer_size)),
            breakpoint_method=str(settings.semantic_breakpoint_method or "percentile"),
            breakpoint_percentile=float(settings.semantic_breakpoint_percentile),
            breakpoint_std_amount=float(settings.semantic_breakpoint_std_amount),
            breakpoint_iqr_amount=float(settings.semantic_breakpoint_iqr_amount),
            min_chunk_length=int(settings.semantic_min_chunk_length),
            max_chunk_length=int(settings.semantic_max_chunk_length),
            overlap=max(0, int(settings.semantic_overlap)),
            embed_batch_size=max(1, int(settings.semantic_embed_batch_size)),
            recursive_overlap=max(0, int(settings.semantic_recursive_overlap)),
        )


def should_trigger_semantic(
    text: str,
    *,
    kind: str,
    config: SemanticConfig | None = None,
    sentences: list[Sentence] | None = None,
) -> bool:
    cfg = config or SemanticConfig.from_settings()
    if not cfg.enabled:
        return False
    if kind not in {"paragraph", "list", "image", "caption", "text"}:
        return False
    cleaned = (text or "").strip()
    if len(cleaned) < cfg.min_text_length:
        return False
    sent = sentences if sentences is not None else SentenceSplitter().split(cleaned)
    return len(sent) >= cfg.min_sentences


class SemanticSplitter:
    """Lightweight LlamaIndex-style semantic splitter, project-compatible."""

    def __init__(
        self,
        *,
        embed_fn: EmbedFn,
        config: SemanticConfig | None = None,
        model_name: str = "bge-m3",
        index_version: str = "4",
        sentence_splitter: SentenceSplitter | None = None,
        cache: VersionedEmbedCache | None = None,
    ) -> None:
        self.embed_fn = embed_fn
        self.config = config or SemanticConfig.from_settings()
        self.sentence_splitter = sentence_splitter or SentenceSplitter()
        self.cache = cache or VersionedEmbedCache(model_name=model_name, index_version=index_version)
        self.model_name = model_name
        self.index_version = index_version

    def split(self, text: str, *, kind: str = "paragraph") -> SemanticSplitResult:
        started = time.perf_counter()
        stats: dict[str, Any] = {
            "triggered": False,
            "sentence_count": 0,
            "sentence_embeddings": 0,
            "semantic_chunks": 0,
            "recursive_fallback_count": 0,
            "merged_short_count": 0,
            "elapsed_ms": 0.0,
            "cache_hits": 0,
            "cache_misses": 0,
            "kind": kind,
        }
        cleaned = (text or "").strip()
        if not cleaned:
            stats["elapsed_ms"] = (time.perf_counter() - started) * 1000
            return SemanticSplitResult(chunks=[], stats=stats)

        sentences = self.sentence_splitter.split(cleaned)
        stats["sentence_count"] = len(sentences)

        if not should_trigger_semantic(cleaned, kind=kind, config=self.config, sentences=sentences):
            # Caller should use structural path; still return whole text as one structural piece.
            stats["elapsed_ms"] = (time.perf_counter() - started) * 1000
            return SemanticSplitResult(
                chunks=[
                    SemanticChunk(
                        text=cleaned,
                        start_char=0,
                        end_char=len(cleaned),
                        sentence_start=0,
                        sentence_end=max(0, len(sentences) - 1),
                        group_id=str(uuid.uuid4()),
                        chunking_method="structural",
                    )
                ],
                stats=stats,
            )

        stats["triggered"] = True
        if len(sentences) <= 1:
            chunks = self._finalize_groups(
                [self._group_from_sentences(cleaned, sentences, 0, len(sentences))],
                stats,
            )
            stats["elapsed_ms"] = (time.perf_counter() - started) * 1000
            return SemanticSplitResult(chunks=chunks, stats=stats)

        windows = self._build_windows(sentences)
        embeddings = self.cache.get_many(
            windows,
            self.embed_fn,
            batch_size=self.config.embed_batch_size,
        )
        stats["sentence_embeddings"] = len(embeddings)
        stats["cache_hits"] = self.cache.hits
        stats["cache_misses"] = self.cache.misses

        distances = [
            cosine_distance(embeddings[i], embeddings[i + 1]) for i in range(len(embeddings) - 1)
        ]
        threshold = self._distance_threshold(distances)
        breakpoints = [index for index, distance in enumerate(distances) if distance > threshold]
        stats["breakpoint_method"] = (self.config.breakpoint_method or "percentile").lower()
        stats["breakpoint_threshold"] = threshold
        stats["breakpoint_count"] = len(breakpoints)
        groups = self._groups_from_breakpoints(cleaned, sentences, breakpoints, distances)
        groups = self._merge_short_groups(groups, distances)
        stats["merged_short_count"] = max(0, len(groups))  # refined below via finalize
        chunks = self._finalize_groups(groups, stats)
        stats["semantic_chunks"] = sum(1 for c in chunks if c.chunking_method == "semantic")
        stats["elapsed_ms"] = (time.perf_counter() - started) * 1000
        logger.info(
            "semantic_split kind=%s sentences=%s embeddings=%s chunks=%s recursive=%s method=%s elapsed_ms=%.1f",
            kind,
            stats["sentence_count"],
            stats["sentence_embeddings"],
            len(chunks),
            stats["recursive_fallback_count"],
            stats["breakpoint_method"],
            stats["elapsed_ms"],
        )
        return SemanticSplitResult(chunks=chunks, stats=stats)

    def _build_windows(self, sentences: list[Sentence]) -> list[str]:
        buffer_size = self.config.buffer_size
        windows: list[str] = []
        for index, _sentence in enumerate(sentences):
            left = max(0, index - buffer_size)
            right = min(len(sentences), index + buffer_size + 1)
            windows.append("".join(item.text for item in sentences[left:right]))
        return windows

    def _distance_threshold(self, distances: list[float]) -> float:
        return breakpoint_threshold(
            distances,
            method=self.config.breakpoint_method,
            percentile_value=self.config.breakpoint_percentile,
            std_amount=self.config.breakpoint_std_amount,
            iqr_amount=self.config.breakpoint_iqr_amount,
        )

    def _groups_from_breakpoints(
        self,
        text: str,
        sentences: list[Sentence],
        breakpoints: list[int],
        distances: list[float],
    ) -> list[SemanticChunk]:
        groups: list[SemanticChunk] = []
        start = 0
        for bp in breakpoints:
            score = distances[bp] if 0 <= bp < len(distances) else None
            groups.append(
                self._group_from_sentences(
                    text,
                    sentences,
                    start,
                    bp + 1,
                    boundary_score=score,
                )
            )
            start = bp + 1
        if start < len(sentences):
            groups.append(self._group_from_sentences(text, sentences, start, len(sentences)))
        return [g for g in groups if g.text.strip()]

    def _group_from_sentences(
        self,
        text: str,
        sentences: list[Sentence],
        start_i: int,
        end_i: int,
        *,
        boundary_score: float | None = None,
    ) -> SemanticChunk:
        slice_sents = sentences[start_i:end_i]
        meta: dict[str, Any] = {}
        if boundary_score is not None:
            meta["semantic_boundary_score"] = float(boundary_score)
        if not slice_sents:
            return SemanticChunk(
                text="",
                start_char=0,
                end_char=0,
                sentence_start=start_i,
                sentence_end=max(start_i, end_i - 1),
                group_id=str(uuid.uuid4()),
                metadata=meta,
            )
        start_char = slice_sents[0].start
        end_char = slice_sents[-1].end
        body = text[start_char:end_char]
        return SemanticChunk(
            text=body.strip(),
            start_char=start_char,
            end_char=end_char,
            sentence_start=start_i,
            sentence_end=end_i - 1,
            group_id=str(uuid.uuid4()),
            chunking_method="semantic",
            metadata=meta,
        )

    def _boundary_distance(self, left: SemanticChunk, distances: list[float]) -> float | None:
        # Distance between left's last sentence and the next sentence.
        idx = left.sentence_end
        if 0 <= idx < len(distances):
            return distances[idx]
        return None

    def _merge_short_groups(
        self,
        groups: list[SemanticChunk],
        distances: list[float],
    ) -> list[SemanticChunk]:
        if len(groups) < 2:
            return groups
        min_len = self.config.min_chunk_length
        max_len = self.config.max_chunk_length
        merged = list(groups)

        changed = True
        while changed and len(merged) > 1:
            changed = False
            for index, group in enumerate(merged):
                if len(group.text) >= min_len:
                    continue
                left_dist = (
                    self._boundary_distance(merged[index - 1], distances) if index > 0 else None
                )
                right_dist = self._boundary_distance(group, distances) if index + 1 < len(merged) else None

                prefer_left = False
                prefer_right = False
                if left_dist is not None and right_dist is not None:
                    prefer_left = left_dist <= right_dist
                    prefer_right = not prefer_left
                elif left_dist is not None:
                    prefer_left = True
                elif right_dist is not None:
                    prefer_right = True
                else:
                    prefer_left = index > 0

                if prefer_left and index > 0:
                    neighbor = merged[index - 1]
                    combined = f"{neighbor.text}{group.text}"
                    if len(combined) <= max_len * 2:
                        meta = dict(neighbor.metadata or {})
                        # Keep the surviving right-edge score when merging leftward.
                        if group.metadata.get("semantic_boundary_score") is not None:
                            meta["semantic_boundary_score"] = group.metadata["semantic_boundary_score"]
                        merged[index - 1] = SemanticChunk(
                            text=combined.strip(),
                            start_char=neighbor.start_char,
                            end_char=group.end_char,
                            sentence_start=neighbor.sentence_start,
                            sentence_end=group.sentence_end,
                            group_id=neighbor.group_id,
                            chunking_method="semantic",
                            metadata=meta,
                        )
                        del merged[index]
                        changed = True
                        break
                if prefer_right and index + 1 < len(merged):
                    neighbor = merged[index + 1]
                    combined = f"{group.text}{neighbor.text}"
                    if len(combined) <= max_len * 2:
                        meta = dict(group.metadata or {})
                        if neighbor.metadata.get("semantic_boundary_score") is not None:
                            meta["semantic_boundary_score"] = neighbor.metadata["semantic_boundary_score"]
                        merged[index] = SemanticChunk(
                            text=combined.strip(),
                            start_char=group.start_char,
                            end_char=neighbor.end_char,
                            sentence_start=group.sentence_start,
                            sentence_end=neighbor.sentence_end,
                            group_id=group.group_id,
                            chunking_method="semantic",
                            metadata=meta,
                        )
                        del merged[index + 1]
                        changed = True
                        break
        return merged

    def _finalize_groups(self, groups: list[SemanticChunk], stats: dict[str, Any]) -> list[SemanticChunk]:
        max_len = self.config.max_chunk_length
        overlap = self.config.recursive_overlap if self.config.overlap == 0 else self.config.overlap
        # Spec: semantic itself has overlap=0; recursive fallback uses 100.
        recursive_overlap = self.config.recursive_overlap if self.config.overlap == 0 else overlap

        out: list[SemanticChunk] = []
        short_merges = 0
        for group in groups:
            text = group.text.strip()
            if not text:
                continue
            if len(text) <= max_len:
                out.append(group)
                continue
            pieces = recursive_character_split(
                text,
                max_length=max_len,
                overlap=recursive_overlap,
            )
            stats["recursive_fallback_count"] = int(stats.get("recursive_fallback_count") or 0) + max(
                0, len(pieces) - 1
            )
            cursor = group.start_char
            base_meta = {
                "semantic_group_id": group.group_id,
                "fallback": "recursive_character",
                **(group.metadata or {}),
            }
            for piece in pieces:
                # Approximate char mapping inside the group text.
                # Strip overlap prefix when locating (overlap may prepend prior tail).
                probe = piece[-min(32, len(piece)) :] if len(piece) > 32 else piece
                rel = text.find(probe)
                if rel >= 0:
                    start = group.start_char + max(0, rel - (len(piece) - len(probe)))
                    end = start + len(piece)
                    # Prefer exact suffix match inside original group text.
                    exact = text.find(piece) if piece in text else -1
                    if exact >= 0:
                        start = group.start_char + exact
                        end = start + len(piece)
                    cursor = end
                else:
                    start = cursor
                    end = min(group.end_char, start + len(piece))
                    cursor = end
                out.append(
                    SemanticChunk(
                        text=piece,
                        start_char=start,
                        end_char=end,
                        sentence_start=group.sentence_start,
                        sentence_end=group.sentence_end,
                        group_id=group.group_id,
                        chunking_method="recursive",
                        metadata=dict(base_meta),
                    )
                )
        stats["merged_short_count"] = short_merges
        return out
