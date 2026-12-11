from __future__ import annotations

import time
import uuid
from typing import Any

from app.evaluation.metrics_generation import aggregate_generation, score_generation_case
from app.evaluation.metrics_retrieval import aggregate_retrieval, score_retrieval_case
from app.evaluation.models import EvalCase, EvalDataset, StrategyConfig

# HybridRetriever imported lazily to avoid reranking↔retrieval import cycles during unit tests.


def _preferred_ids(sources: list[dict[str, Any]]) -> tuple[list[str], list[str], list[str]]:
    chunk_ids: list[str] = []
    doc_ids: list[str] = []
    contexts: list[str] = []
    for source in sources:
        chunk_id = str(source.get("chunk_id") or "").strip()
        doc_id = str(source.get("document_id") or "").strip()
        content = str(source.get("content") or "")
        if chunk_id:
            chunk_ids.append(chunk_id)
        if doc_id:
            doc_ids.append(doc_id)
        if content:
            contexts.append(content)
    return chunk_ids, doc_ids, contexts


def _gold_ids(case: EvalCase) -> list[str]:
    return list(case.gold_chunk_ids) or list(case.gold_document_ids)


def score_case_offline(
    case: EvalCase,
    *,
    ks: tuple[int, ...] = (1, 3, 5, 10),
    top_k: int | None = None,
) -> dict[str, Any]:
    predicted = list(case.predicted_chunk_ids) or list(case.predicted_document_ids)
    contexts = list(case.predicted_contexts)
    if top_k is not None and top_k >= 0:
        predicted = predicted[:top_k]
        contexts = contexts[:top_k]
    gold = _gold_ids(case)
    retrieval = score_retrieval_case(predicted, gold, ks=ks)
    chunk_ids = list(case.predicted_chunk_ids)[: len(contexts)] if case.predicted_chunk_ids else [""] * len(contexts)
    doc_ids = list(case.predicted_document_ids)[: len(contexts)] if case.predicted_document_ids else [""] * len(contexts)
    if top_k is not None and top_k >= 0:
        chunk_ids = chunk_ids[:top_k]
        doc_ids = doc_ids[:top_k]
    sources = [
        {
            "document_id": doc_id,
            "chunk_id": chunk_id,
            "content": context,
            "source_name": "eval",
        }
        for chunk_id, doc_id, context in zip(chunk_ids, doc_ids, contexts, strict=False)
    ]
    if not sources and contexts:
        sources = [
            {"document_id": "", "chunk_id": "", "content": text, "source_name": "eval"}
            for text in contexts
        ]
    generation = score_generation_case(
        question=case.question,
        answer=case.predicted_answer,
        contexts=contexts,
        predicted_ids=predicted,
        gold_ids=gold,
        sources=sources,
        expect_refuse=case.expect_refuse,
    )
    return {
        "id": case.id,
        "category": case.category,
        "retrieval": retrieval,
        "generation": generation,
    }


async def retrieve_with_strategy(
    retriever: Any,
    *,
    tenant_id: str,
    kb_id: str,
    question: str,
    strategy: StrategyConfig,
) -> dict[str, Any]:
    """Run retrieval under a named strategy by temporarily swapping reranker/mode."""
    from app.reranking.noop import NoopReranker

    original_reranker = retriever.reranker
    try:
        if not strategy.use_reranker:
            retriever.reranker = NoopReranker()
        result = await retriever.retrieve(
            tenant_id=tenant_id,
            kb_id=kb_id,
            question=question,
            retrieval_top_k=strategy.retrieval_top_k,
            rerank_top_k=strategy.rerank_top_k,
            expand_parents=strategy.expand_parents,
        )
        sources = list(result.get("sources") or [])
        if strategy.mode == "dense":
            sources = [
                source
                for source in sources
                if "dense" in ((source.get("retrieval") or {}).get("sources") or ["dense"])
            ] or sources
        elif strategy.mode == "bm25":
            # Prefer items that have bm25 ranks; fall back to fused order.
            ranked = sorted(
                sources,
                key=lambda item: ((item.get("retrieval") or {}).get("ranks") or {}).get("bm25", 10_000),
            )
            sources = ranked[: strategy.rerank_top_k] or sources[: strategy.rerank_top_k]
        return {"sources": sources[: strategy.rerank_top_k], "debug": result.get("debug") or {}}
    finally:
        retriever.reranker = original_reranker


async def run_live_case(
    case: EvalCase,
    *,
    retriever: Any,
    tenant_id: str,
    kb_id: str,
    strategy: StrategyConfig,
    generator=None,
    ks: tuple[int, ...] = (1, 3, 5, 10),
) -> dict[str, Any]:
    started = time.perf_counter()
    retrieved = await retrieve_with_strategy(
        retriever,
        tenant_id=tenant_id,
        kb_id=kb_id,
        question=case.question,
        strategy=strategy,
    )
    sources = list(retrieved.get("sources") or [])
    chunk_ids, doc_ids, contexts = _preferred_ids(sources)
    predicted = chunk_ids if case.gold_chunk_ids else doc_ids
    gold = _gold_ids(case)
    retrieval = score_retrieval_case(predicted, gold, ks=ks)

    answer = case.predicted_answer
    refuse = False
    if generator is not None:
        gen = await generator.generate(case.question, case.history, sources)
        answer = str(gen.get("answer") or "")
        refuse = bool(gen.get("refuse"))
    generation = score_generation_case(
        question=case.question,
        answer=answer,
        contexts=contexts,
        predicted_ids=predicted,
        gold_ids=gold,
        sources=sources,
        expect_refuse=case.expect_refuse,
    )
    return {
        "id": case.id,
        "category": case.category,
        "question": case.question,
        "predicted_chunk_ids": chunk_ids,
        "predicted_document_ids": doc_ids,
        "answer": answer,
        "refuse": refuse,
        "retrieval": retrieval,
        "generation": generation,
        "latency_ms": int((time.perf_counter() - started) * 1000),
        "debug": retrieved.get("debug") or {},
    }


def summarize_case_rows(rows: list[dict[str, Any]]) -> dict[str, Any]:
    retrieval_rows = [row["retrieval"] for row in rows if "retrieval" in row]
    generation_rows = [row["generation"] for row in rows if "generation" in row]
    by_category: dict[str, list[dict[str, Any]]] = {}
    for row in rows:
        by_category.setdefault(str(row.get("category") or "unknown"), []).append(row)
    category_summary = {
        name: {
            "cases": len(items),
            "retrieval": aggregate_retrieval([item["retrieval"] for item in items]),
            "generation": aggregate_generation([item["generation"] for item in items]),
        }
        for name, items in sorted(by_category.items())
    }
    return {
        "retrieval": aggregate_retrieval(retrieval_rows),
        "generation": aggregate_generation(generation_rows),
        "by_category": category_summary,
        "case_count": len(rows),
    }


async def run_dataset(
    dataset: EvalDataset,
    *,
    strategy: StrategyConfig,
    mode: str = "offline",
    retriever: Any | None = None,
    generator=None,
    tenant_id: str = "eval",
    kb_id: str = "eval",
) -> dict[str, Any]:
    run_id = str(uuid.uuid4())
    started = time.perf_counter()
    rows: list[dict[str, Any]] = []
    if mode == "offline":
        for case in dataset.cases:
            rows.append(score_case_offline(case, top_k=strategy.rerank_top_k))
    else:
        if retriever is None:
            raise ValueError("live 评估需要 HybridRetriever")
        for case in dataset.cases:
            rows.append(
                await run_live_case(
                    case,
                    retriever=retriever,
                    tenant_id=tenant_id,
                    kb_id=kb_id,
                    strategy=strategy,
                    generator=generator,
                )
            )
    summary = summarize_case_rows(rows)
    return {
        "run_id": run_id,
        "dataset": {"name": dataset.name, "version": dataset.version, "cases": len(dataset.cases)},
        "strategy": strategy.to_dict(),
        "mode": mode,
        "summary": summary,
        "cases": rows,
        "latency_ms": int((time.perf_counter() - started) * 1000),
    }
