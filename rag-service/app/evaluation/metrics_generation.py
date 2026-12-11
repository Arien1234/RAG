from __future__ import annotations

import re
from typing import Sequence

from app.generation.citations import validate_citations

LATIN_RE = re.compile(r"[A-Za-z0-9_]{3,}")
CJK_RE = re.compile(r"[\u4e00-\u9fff]+")


def _tokens(text: str) -> set[str]:
    tokens: set[str] = {item.lower() for item in LATIN_RE.findall(text or "")}
    for block in CJK_RE.findall(text or ""):
        if len(block) == 1:
            tokens.add(block)
            continue
        for index in range(len(block) - 1):
            tokens.add(block[index : index + 2])
    return tokens


def _overlap_ratio(a: set[str], b: set[str]) -> float:
    if not a:
        return 0.0
    if not b:
        return 0.0
    return len(a & b) / len(a)


def faithfulness(answer: str, contexts: Sequence[str]) -> float:
    """Heuristic: fraction of answer tokens covered by retrieved contexts."""
    answer_tokens = _tokens(answer)
    if not answer_tokens:
        return 0.0
    context_tokens: set[str] = set()
    for item in contexts:
        context_tokens |= _tokens(item)
    if not context_tokens:
        return 0.0
    return _overlap_ratio(answer_tokens, context_tokens)


def answer_relevancy(question: str, answer: str) -> float:
    q = _tokens(question)
    a = _tokens(answer)
    if not q or not a:
        return 0.0
    return len(q & a) / len(q)


def context_precision(predicted_ids: Sequence[str], gold_ids: Sequence[str]) -> float:
    gold = {str(x) for x in gold_ids if str(x)}
    pred = [str(x) for x in predicted_ids if str(x)]
    if not pred:
        return 0.0
    if not gold:
        return 0.0
    hit = sum(1 for item in pred if item in gold)
    return hit / len(pred)


def context_recall(predicted_ids: Sequence[str], gold_ids: Sequence[str]) -> float:
    gold = {str(x) for x in gold_ids if str(x)}
    if not gold:
        return 1.0
    pred = {str(x) for x in predicted_ids if str(x)}
    return len(pred & gold) / len(gold)


def citation_accuracy(answer: str, sources: list[dict]) -> float:
    report = validate_citations(answer, sources, require_overlap=True)
    cited = report.get("cited_indices") or []
    if not cited:
        # Refuse-style answers without citations score 1.0 when no sources / refuse text
        if not sources:
            return 1.0
        refuse_like = any(
            marker in (answer or "")
            for marker in ("不足以回答", "没有找到", "无法给出有依据", "资料不足", "无法回答")
        )
        return 1.0 if refuse_like else 0.0
    invalid = set(report.get("invalid_indices") or [])
    weak = set(report.get("weak_indices") or [])
    good = [index for index in cited if index not in invalid and index not in weak]
    return len(good) / len(cited)


def score_generation_case(
    *,
    question: str,
    answer: str,
    contexts: Sequence[str],
    predicted_ids: Sequence[str],
    gold_ids: Sequence[str],
    sources: list[dict] | None = None,
    expect_refuse: bool = False,
) -> dict[str, float]:
    refuse_hit = 1.0 if expect_refuse and any(
        marker in (answer or "")
        for marker in ("不足以回答", "没有找到", "无法给出有依据", "资料不足", "无法回答", "相关度不足")
    ) else (0.0 if expect_refuse else None)
    row = {
        "faithfulness": faithfulness(answer, contexts),
        "answer_relevancy": answer_relevancy(question, answer),
        "context_precision": context_precision(predicted_ids, gold_ids),
        "context_recall": context_recall(predicted_ids, gold_ids),
        "citation_accuracy": citation_accuracy(answer, sources or []),
    }
    if refuse_hit is not None:
        row["refuse_accuracy"] = refuse_hit
    return row


def aggregate_generation(rows: list[dict[str, float]]) -> dict[str, float]:
    if not rows:
        return {
            "cases": 0.0,
            "faithfulness": 0.0,
            "answer_relevancy": 0.0,
            "context_precision": 0.0,
            "context_recall": 0.0,
            "citation_accuracy": 0.0,
        }
    keys = sorted({key for row in rows for key in row.keys()})
    out: dict[str, float] = {"cases": float(len(rows))}
    for key in keys:
        values = [float(row[key]) for row in rows if key in row]
        if values:
            out[key] = sum(values) / len(values)
    return {key: round(value, 6) for key, value in out.items()}
