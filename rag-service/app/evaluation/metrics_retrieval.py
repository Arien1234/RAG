from __future__ import annotations

import math
from typing import Iterable, Sequence


def _as_set(items: Iterable[str]) -> set[str]:
    return {str(item) for item in items if str(item)}


def recall_at_k(predicted: Sequence[str], gold: Sequence[str], k: int) -> float:
    gold_set = _as_set(gold)
    top = list(predicted)[:k]
    # Empty gold = unanswerable: success only when the system returns nothing.
    if not gold_set:
        return 1.0 if not top else 0.0
    hit = _as_set(top) & gold_set
    return len(hit) / len(gold_set)


def precision_at_k(predicted: Sequence[str], gold: Sequence[str], k: int) -> float:
    gold_set = _as_set(gold)
    top = list(predicted)[:k]
    if not gold_set:
        return 1.0 if not top else 0.0
    if not top:
        return 0.0
    hit = sum(1 for item in top if item in gold_set)
    return hit / len(top)


def mrr(predicted: Sequence[str], gold: Sequence[str]) -> float:
    gold_set = _as_set(gold)
    if not gold_set:
        return 1.0 if not list(predicted) else 0.0
    for index, item in enumerate(predicted, start=1):
        if item in gold_set:
            return 1.0 / index
    return 0.0


def ndcg_at_k(predicted: Sequence[str], gold: Sequence[str], k: int) -> float:
    gold_set = _as_set(gold)
    top = list(predicted)[:k]
    if not gold_set:
        return 1.0 if not top else 0.0
    dcg = 0.0
    for index, item in enumerate(top, start=1):
        if item in gold_set:
            dcg += 1.0 / math.log2(index + 1)
    ideal_hits = min(len(gold_set), k)
    idcg = sum(1.0 / math.log2(index + 1) for index in range(1, ideal_hits + 1))
    if idcg <= 0:
        return 0.0
    return dcg / idcg


def aggregate_retrieval(
    rows: list[dict[str, float]],
    *,
    ks: Sequence[int] = (1, 3, 5, 10),
) -> dict[str, float]:
    if not rows:
        return {f"recall@{k}": 0.0 for k in ks} | {
            f"precision@{k}": 0.0 for k in ks
        } | {f"ndcg@{k}": 0.0 for k in ks} | {"mrr": 0.0, "cases": 0.0}
    out: dict[str, float] = {"cases": float(len(rows)), "mrr": sum(r["mrr"] for r in rows) / len(rows)}
    for k in ks:
        out[f"recall@{k}"] = sum(r[f"recall@{k}"] for r in rows) / len(rows)
        out[f"precision@{k}"] = sum(r[f"precision@{k}"] for r in rows) / len(rows)
        out[f"ndcg@{k}"] = sum(r[f"ndcg@{k}"] for r in rows) / len(rows)
    return {key: round(value, 6) for key, value in out.items()}


def score_retrieval_case(
    predicted_ids: Sequence[str],
    gold_ids: Sequence[str],
    *,
    ks: Sequence[int] = (1, 3, 5, 10),
) -> dict[str, float]:
    row = {"mrr": mrr(predicted_ids, gold_ids)}
    for k in ks:
        row[f"recall@{k}"] = recall_at_k(predicted_ids, gold_ids, k)
        row[f"precision@{k}"] = precision_at_k(predicted_ids, gold_ids, k)
        row[f"ndcg@{k}"] = ndcg_at_k(predicted_ids, gold_ids, k)
    return row
