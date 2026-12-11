"""A/B/C compare chunking strategies on the same fixtures.

Modes:
  A — structural only (semantic off; recursive token/char pack)
  B — recursive-focused structural path (same as A; metrics isolate recursive cuts)
  C — structure + BGE-M3 semantic breakpoints

Usage (Windows):
  cd D:\\web-rag\\rag-service
  .\\.venv\\Scripts\\python scripts\\ab_semantic_chunking.py
  .\\.venv\\Scripts\\python scripts\\ab_semantic_chunking.py --live
  .\\.venv\\Scripts\\python scripts\\ab_semantic_chunking.py --formats md,txt,html
"""

from __future__ import annotations

import argparse
import json
import math
import statistics
import sys
import time
from pathlib import Path
from typing import Any

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT))

from app.chunking.pipeline import chunk_document  # noqa: E402
from app.chunking.semantic.splitter import SemanticConfig, SemanticSplitter  # noqa: E402
from app.structure.hierarchy import assign_hierarchy  # noqa: E402

FIXTURES = ROOT / "tests" / "fixtures"


def _topic_vector(topic: int, dim: int = 32) -> list[float]:
    vec = [0.0] * dim
    vec[topic % dim] = 1.0
    norm = math.sqrt(sum(x * x for x in vec)) or 1.0
    return [x / norm for x in vec]


def fake_embed(texts: list[str]) -> list[list[float]]:
    out = []
    for text in texts:
        lower = text.lower()
        if any(k in lower for k in ("数据库", "postgres", "sql", "redis", "qdrant", "excel", "表格")):
            out.append(_topic_vector(8))
        elif any(k in lower for k in ("向量", "检索", "embedding", "召回", "pdf", "幻灯")):
            out.append(_topic_vector(4))
        elif any(k in lower for k in ("python", "前端", "vue", "nest", "word", "markdown")):
            out.append(_topic_vector(1))
        else:
            out.append(_topic_vector(2))
    return out


SAMPLE_MD = """
# 知页系统说明

## 前端与业务

Vue 3 负责界面交互。NestJS 负责账号权限与对话落库。Pinia 保证问答流式状态在切页后仍可继续。

## 检索与向量

混合检索结合 Dense 与 BM25。RRF 融合多路召回结果。Embedding 使用 BGE-M3 的 1024 维 Dense 向量。

## 数据库

PostgreSQL 保存用户、知识库与对话。Redis 保存任务状态。Qdrant 保存 chunk 向量与过滤字段。

## 生成

大模型只根据检索资料回答。没有可用资料时拒答。引用校验在服务端完成。
""" * 3


def load_elements(fmt: str):
    from app.parsers import parse_file
    from app.parsers.html_parser import parse_html
    from app.parsers.markdown_parser import parse_markdown
    from app.parsers.text_parser import parse_csv, parse_plain

    if fmt == "inline-md":
        return assign_hierarchy(parse_markdown(SAMPLE_MD)), SAMPLE_MD

    files = {
        "md": "sample.md",
        "txt": "sample.txt",
        "html": "sample.html",
        "csv": "sample.csv",
        "pdf": "sample.pdf",
        "docx": "sample.docx",
        "xlsx": "sample.xlsx",
        "pptx": "sample.pptx",
    }
    if fmt not in files:
        raise ValueError(f"unsupported format: {fmt}")
    path = FIXTURES / files[fmt]
    if not path.exists():
        raise FileNotFoundError(path)

    if fmt == "md":
        raw = path.read_text(encoding="utf-8")
        return assign_hierarchy(parse_markdown(raw)), raw
    if fmt == "txt":
        raw = path.read_text(encoding="utf-8")
        return assign_hierarchy(parse_plain(raw)), raw
    if fmt == "html":
        raw = path.read_text(encoding="utf-8")
        return assign_hierarchy(parse_html(raw)), raw
    if fmt == "csv":
        raw = path.read_text(encoding="utf-8")
        return assign_hierarchy(parse_csv(raw)), raw

    elements = parse_file(path)
    return assign_hierarchy(elements), str(path)


def summarize_chunks(label: str, chunks: list[Any], elapsed_ms: float, *, short_max: int = 80, long_min: int = 900) -> dict:
    bodies = [getattr(c, "body", None) or getattr(c, "text", "") for c in chunks]
    lengths = [len(b) for b in bodies]
    pages = {getattr(c, "page_number", None) for c in chunks}
    sections = {getattr(c, "section", None) for c in chunks}
    methods = {}
    for c in chunks:
        meta = getattr(c, "metadata", None) or {}
        method = meta.get("chunking_method") or "unknown"
        methods[method] = methods.get(method, 0) + 1
    return {
        "label": label,
        "chunk_count": len(bodies),
        "avg_len": round(statistics.mean(lengths), 1) if lengths else 0,
        "p50_len": int(statistics.median(lengths)) if lengths else 0,
        "min_len": min(lengths) if lengths else 0,
        "max_len": max(lengths) if lengths else 0,
        "too_short": sum(1 for n in lengths if n < short_max),
        "too_long": sum(1 for n in lengths if n > long_min),
        "pages_kept": sorted(p for p in pages if p is not None),
        "section_count": len([s for s in sections if s]),
        "methods": methods,
        "elapsed_ms": round(elapsed_ms, 1),
    }


def run_structural(elements, *, child_tokens: int = 900, overlap_tokens: int = 120) -> tuple[list, float]:
    import app.config as config_mod

    old = config_mod.settings.semantic_chunking_enabled
    config_mod.settings.semantic_chunking_enabled = False
    try:
        started = time.perf_counter()
        result = chunk_document(
            elements,
            child_tokens=child_tokens,
            overlap_tokens=overlap_tokens,
            enable_parent_child=True,
            strategy="structure",
            embedder=None,
        )
        elapsed = (time.perf_counter() - started) * 1000
        return result["children"], elapsed
    finally:
        config_mod.settings.semantic_chunking_enabled = old


def run_semantic_pipeline(elements, embed_fn, *, child_tokens: int = 900, overlap_tokens: int = 120):
    from app.embedding.base import EmbeddedBatch, EmbeddingProvider

    class FnProvider(EmbeddingProvider):
        async def embed_documents(self, texts: list[str]) -> EmbeddedBatch:
            dense = embed_fn(texts)
            return EmbeddedBatch(
                dense=dense,
                sparse=[None] * len(dense),
                model_name="ab",
                dimension=len(dense[0]) if dense else 0,
                index_version="ab",
            )

        async def embed_query(self, text: str) -> EmbeddedBatch:
            return await self.embed_documents([text])

        def get_dimension(self) -> int:
            return 32

        def get_model_name(self) -> str:
            return "ab"

        def get_index_version(self) -> str:
            return "ab"

    import app.config as config_mod

    old_enabled = config_mod.settings.semantic_chunking_enabled
    old_min = config_mod.settings.semantic_min_text_length
    config_mod.settings.semantic_chunking_enabled = True
    # Fixtures are short; lower gate for offline A/B only.
    config_mod.settings.semantic_min_text_length = min(200, old_min)
    try:
        started = time.perf_counter()
        result = chunk_document(
            elements,
            child_tokens=child_tokens,
            overlap_tokens=overlap_tokens,
            enable_parent_child=True,
            strategy="structure",
            embedder=FnProvider(),
        )
        elapsed = (time.perf_counter() - started) * 1000
        return result["children"], elapsed, result.get("semantic_stats") or []
    finally:
        config_mod.settings.semantic_chunking_enabled = old_enabled
        config_mod.settings.semantic_min_text_length = old_min


def live_embed_fn():
    import asyncio

    from app.chunking.semantic.async_embed import make_sync_embed_fn
    from app.embedding import get_embedding_provider

    provider = get_embedding_provider()
    embed = make_sync_embed_fn(provider, batch_size=8)

    def _close() -> None:
        close = getattr(provider, "close", None)
        if not close:
            return
        maybe = close()
        if asyncio.iscoroutine(maybe):
            asyncio.run(maybe)

    return embed, _close


LONG_PARAGRAPH = (
    "Python 是一种高级编程语言。Python 广泛应用于人工智能领域。"
    "机器学习是人工智能的重要分支。深度学习使用神经网络。"
    "PostgreSQL 是一种关系型数据库。它支持事务和复杂 SQL 查询。"
    "关系型数据库强调一致性与事务边界。向量检索通常搭配专用向量库使用。"
) * 8


def compare_long_paragraph(*, live: bool) -> dict:
    """Force a single long paragraph so semantic breakpoints are measurable."""
    from app.chunking.semantic.recursive import recursive_character_split
    from app.structure.elements import Element

    elements = assign_hierarchy([Element("paragraph", LONG_PARAGRAPH, section_path=["长文"], element_id="long1")])
    a_chunks, a_ms = run_structural(elements, child_tokens=900, overlap_tokens=120)

    started = time.perf_counter()
    recursive_bodies = recursive_character_split(LONG_PARAGRAPH, max_length=700, overlap=100)
    b_ms = (time.perf_counter() - started) * 1000
    b_proxy = [type("C", (), {"body": t, "page_number": None, "section": "长文", "metadata": {"chunking_method": "recursive"}})() for t in recursive_bodies]

    embed = fake_embed
    close = None
    if live:
        embed, close = live_embed_fn()
    try:
        c_chunks, c_ms, stats = run_semantic_pipeline(elements, embed, child_tokens=900, overlap_tokens=120)
    finally:
        if close:
            close()

    return {
        "format": "long-paragraph",
        "A_structural": summarize_chunks("A_structural", a_chunks, a_ms),
        "B_recursive_only": summarize_chunks("B_recursive_only", b_proxy, b_ms),
        "C_structure_semantic": summarize_chunks("C_structure_semantic", c_chunks, c_ms),
        "semantic_stats": stats,
        "note": "Synthetic long body to exercise semantic breakpoints; fixtures above are intentionally short.",
    }


def compare_format(fmt: str, *, live: bool) -> dict:
    elements, _source = load_elements(fmt)
    a_chunks, a_ms = run_structural(elements)
    # B: same structural pipeline after recursive splitter upgrade (no semantic).
    b_chunks, b_ms = run_structural(elements)

    if live:
        embed, close = live_embed_fn()
        try:
            c_chunks, c_ms, stats = run_semantic_pipeline(elements, embed)
        finally:
            close()
    else:
        c_chunks, c_ms, stats = run_semantic_pipeline(elements, fake_embed)

    return {
        "format": fmt,
        "A_structural": summarize_chunks("A_structural", a_chunks, a_ms),
        "B_recursive_structural": summarize_chunks("B_recursive_structural", b_chunks, b_ms),
        "C_structure_semantic": summarize_chunks("C_structure_semantic", c_chunks, c_ms),
        "semantic_stats": stats,
        "note": (
            "A/B share the structural path; B reflects the upgraded recursive separator pack. "
            "Recall@5 / MRR@5 / Hit@5 need a labeled retrieval set — run evaluation suite separately."
        ),
    }


def main() -> None:
    parser = argparse.ArgumentParser()
    parser.add_argument("--live", action="store_true", help="Use Ollama bge-m3")
    parser.add_argument(
        "--formats",
        default="inline-md,md,txt,html,csv,pdf,docx,xlsx,pptx",
        help="Comma-separated formats",
    )
    args = parser.parse_args()

    reports = []
    for fmt in [item.strip() for item in args.formats.split(",") if item.strip()]:
        try:
            reports.append(compare_format(fmt, live=args.live))
        except Exception as error:  # noqa: BLE001
            reports.append({"format": fmt, "error": str(error)[:400]})
    try:
        reports.append(compare_long_paragraph(live=args.live))
    except Exception as error:  # noqa: BLE001
        reports.append({"format": "long-paragraph", "error": str(error)[:400]})

    print(json.dumps({"results": reports, "defaults": {"chunk_size": 900, "chunk_overlap": 120}}, ensure_ascii=False, indent=2))


if __name__ == "__main__":
    main()
