import asyncio
from pathlib import Path

from app.evaluation import (
    StrategyConfig,
    compare_strategies,
    load_dataset,
    render_markdown,
    run_dataset,
    score_case_offline,
    score_generation_case,
    score_retrieval_case,
)
from app.evaluation.metrics_retrieval import mrr, recall_at_k
from app.evaluation.models import EvalCase


def test_retrieval_metrics_basic():
    predicted = ["a", "b", "c"]
    gold = ["b"]
    assert recall_at_k(predicted, gold, 1) == 0.0
    assert recall_at_k(predicted, gold, 2) == 1.0
    assert mrr(predicted, gold) == 0.5
    row = score_retrieval_case(predicted, gold, ks=(1, 2, 3))
    assert row["ndcg@2"] > 0
    assert row["precision@2"] == 0.5


def test_unanswerable_empty_prediction_scores_one():
    row = score_retrieval_case([], [], ks=(1, 3, 5))
    assert row["recall@5"] == 1.0
    assert row["mrr"] == 1.0
    assert row["ndcg@5"] == 1.0


def test_generation_citation_and_refuse():
    sources = [
        {"document_id": "d1", "chunk_id": "c1", "content": "先安装依赖，再执行启动命令。", "source_name": "g"}
    ]
    good = score_generation_case(
        question="如何启动？",
        answer="先安装依赖，再执行启动命令。[1]",
        contexts=[sources[0]["content"]],
        predicted_ids=["c1"],
        gold_ids=["c1"],
        sources=sources,
    )
    assert good["citation_accuracy"] == 1.0
    assert good["context_recall"] == 1.0

    refuse = score_generation_case(
        question="秘密议程？",
        answer="没有找到与问题相关的可靠资料，因此无法给出有依据的回答。",
        contexts=[],
        predicted_ids=[],
        gold_ids=[],
        sources=[],
        expect_refuse=True,
    )
    assert refuse["refuse_accuracy"] == 1.0
    assert refuse["citation_accuracy"] == 1.0


def test_sample_dataset_offline_run_and_compare(tmp_path, monkeypatch):
    dataset = load_dataset("sample_v1.json")
    assert len(dataset.cases) >= 10
    categories = {case.category for case in dataset.cases}
    assert "no_answer" in categories
    assert "multi_turn" in categories

    # Redirect reports into tmp
    monkeypatch.setattr("app.evaluation.report.reports_dir", lambda: tmp_path)
    monkeypatch.setattr("app.evaluation.dataset.reports_dir", lambda: tmp_path)

    single = asyncio.run(
        run_dataset(
            dataset,
            strategy=StrategyConfig(name="offline", mode="hybrid", rerank_top_k=3, use_reranker=False),
            mode="offline",
        )
    )
    assert single["summary"]["retrieval"]["cases"] == float(len(dataset.cases))
    assert single["summary"]["retrieval"]["recall@5"] > 0.5

    compared = asyncio.run(
        compare_strategies(
            dataset,
            [
                StrategyConfig(name="a", mode="hybrid", rerank_top_k=3),
                StrategyConfig(name="b", mode="dense", rerank_top_k=3),
            ],
            mode="offline",
            persist=True,
            primary_metric="recall@5",
        )
    )
    assert compared["kind"] == "compare"
    assert compared["winner"]["strategy"] in {"a", "b"}
    assert "report_paths" in compared
    md = Path(compared["report_paths"]["markdown"]).read_text(encoding="utf-8")
    assert "Strategy comparison" in md
    assert "禁止外推为全局最优" in md or "不代表全局最优" in md


def test_score_case_offline_roundtrip():
    case = EvalCase(
        id="x",
        category="single_fact",
        question="q",
        gold_chunk_ids=["c1"],
        predicted_chunk_ids=["c1", "c2"],
        predicted_contexts=["答案在这里", "无关"],
        predicted_answer="答案在这里。[1]",
    )
    row = score_case_offline(case)
    assert row["retrieval"]["recall@1"] == 1.0
    assert row["generation"]["citation_accuracy"] >= 0.0


def test_render_markdown_run():
    text = render_markdown(
        {
            "kind": "run",
            "generated_at": "now",
            "summary": {
                "retrieval": {"recall@5": 0.8, "mrr": 0.7},
                "generation": {"faithfulness": 0.6},
                "by_category": {},
            },
        }
    )
    assert "recall@5" in text
