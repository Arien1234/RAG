#!/usr/bin/env python3
"""Offline / live RAG evaluation CLI.

Examples:
  python scripts/eval_rag.py --dataset sample_v1.json --mode offline
  python scripts/eval_rag.py --dataset sample_v1.json --mode offline --compare
"""

from __future__ import annotations

import argparse
import asyncio
import json
import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT / "rag-service"))

from app.evaluation import (  # noqa: E402
    StrategyConfig,
    compare_strategies,
    load_dataset,
    run_dataset,
    save_report,
)


async def main() -> int:
    parser = argparse.ArgumentParser(description="Run web-rag evaluation")
    parser.add_argument("--dataset", default="sample_v1.json")
    parser.add_argument("--mode", choices=["offline", "live"], default="offline")
    parser.add_argument("--compare", action="store_true")
    parser.add_argument("--metric", default="recall@5")
    parser.add_argument("--tenant-id", default="eval")
    parser.add_argument("--kb-id", default="eval")
    parser.add_argument("--strategy-name", default="hybrid_rrf")
    parser.add_argument("--strategy-mode", default="hybrid", choices=["dense", "bm25", "hybrid"])
    parser.add_argument("--top-k", type=int, default=3)
    args = parser.parse_args()

    dataset = load_dataset(args.dataset)
    if args.compare:
        payload = await compare_strategies(
            dataset,
            mode=args.mode,
            tenant_id=args.tenant_id,
            kb_id=args.kb_id,
            primary_metric=args.metric,
            persist=True,
            retriever=None if args.mode == "offline" else _live_retriever(),
        )
    else:
        strategy = StrategyConfig(
            name=args.strategy_name,
            mode=args.strategy_mode,
            retrieval_top_k=max(args.top_k * 2, 6),
            rerank_top_k=args.top_k,
            use_reranker=False,
        )
        payload = await run_dataset(
            dataset,
            strategy=strategy,
            mode=args.mode,
            tenant_id=args.tenant_id,
            kb_id=args.kb_id,
            retriever=None if args.mode == "offline" else _live_retriever(),
        )
        paths = save_report({**payload, "kind": "run"}, prefix="run")
        payload["report_paths"] = paths

    print(json.dumps(
        {
            "kind": payload.get("kind", "run"),
            "summary": payload.get("summary") or {
                "winner": payload.get("winner"),
                "strategies": [
                    {
                        "name": item.get("name"),
                        "retrieval": (item.get("summary") or {}).get("retrieval"),
                        "generation": (item.get("summary") or {}).get("generation"),
                    }
                    for item in (payload.get("strategies") or [])
                ],
            },
            "report_paths": payload.get("report_paths"),
            "winner": payload.get("winner"),
        },
        ensure_ascii=False,
        indent=2,
    ))
    return 0


def _live_retriever():
    from app.embedding import get_embedding_provider
    from app.ollama_client import OllamaClient
    from app.retrieval import HybridRetriever
    from app.vector_store import VectorStore

    ollama = OllamaClient()
    store = VectorStore()
    embedder = get_embedding_provider(ollama)
    return HybridRetriever(store, embedder)


if __name__ == "__main__":
    raise SystemExit(asyncio.run(main()))
