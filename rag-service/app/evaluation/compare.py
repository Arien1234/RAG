from __future__ import annotations

from typing import Any

from app.evaluation.models import EvalDataset, StrategyConfig
from app.evaluation.report import save_report
from app.evaluation.runner import run_dataset

# retriever typed as Any to keep offline imports free of retrieval cycles.


DEFAULT_STRATEGIES = [
    StrategyConfig(name="dense_top3", mode="dense", retrieval_top_k=6, rerank_top_k=3, use_reranker=False),
    StrategyConfig(name="bm25_top3", mode="bm25", retrieval_top_k=6, rerank_top_k=3, use_reranker=False),
    StrategyConfig(name="hybrid_rrf", mode="hybrid", retrieval_top_k=6, rerank_top_k=3, use_reranker=False),
    StrategyConfig(name="hybrid_rerank", mode="hybrid", retrieval_top_k=8, rerank_top_k=3, use_reranker=True),
]


def pick_winner(
    strategy_results: list[dict[str, Any]],
    *,
    metric: str = "recall@5",
) -> dict[str, Any]:
    best_name = ""
    best_value = float("-inf")
    for item in strategy_results:
        summary = item.get("summary") or {}
        retrieval = summary.get("retrieval") or {}
        generation = summary.get("generation") or {}
        value = retrieval.get(metric)
        if value is None:
            value = generation.get(metric)
        if value is None:
            continue
        score = float(value)
        if score > best_value:
            best_value = score
            best_name = (item.get("strategy") or {}).get("name") or item.get("name") or ""
    return {
        "metric": metric,
        "strategy": best_name,
        "value": round(best_value, 6) if best_name else None,
        "disclaimer": "仅相对本对比批次与标注集，禁止外推为全局最优。",
    }


async def compare_strategies(
    dataset: EvalDataset,
    strategies: list[StrategyConfig] | None = None,
    *,
    mode: str = "offline",
    retriever: Any | None = None,
    generator=None,
    tenant_id: str = "eval",
    kb_id: str = "eval",
    primary_metric: str = "recall@5",
    persist: bool = True,
) -> dict[str, Any]:
    selected = strategies or DEFAULT_STRATEGIES
    results: list[dict[str, Any]] = []
    for strategy in selected:
        run = await run_dataset(
            dataset,
            strategy=strategy,
            mode=mode,
            retriever=retriever,
            generator=generator,
            tenant_id=tenant_id,
            kb_id=kb_id,
        )
        results.append(
            {
                "name": strategy.name,
                "strategy": strategy.to_dict(),
                "summary": run["summary"],
                "run_id": run["run_id"],
                "latency_ms": run["latency_ms"],
                "cases": run["cases"],
            }
        )
    payload = {
        "kind": "compare",
        "run_id": results[0]["run_id"] if results else "",
        "dataset": {"name": dataset.name, "version": dataset.version, "cases": len(dataset.cases)},
        "mode": mode,
        "strategies": results,
        "winner": pick_winner(results, metric=primary_metric),
    }
    if persist:
        paths = save_report(payload, prefix="compare")
        payload["report_paths"] = paths
    return payload
