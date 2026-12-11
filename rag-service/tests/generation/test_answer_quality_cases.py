"""Fixed quality cases: assert prompt/context behavior for the 8 acceptance scenarios.

These do not call Ollama; they verify the generation *inputs* enforce the desired
organization constraints. Live answer prose can be spot-checked with Ollama separately.
"""

from __future__ import annotations

from app.generation.context import prepare_sources
from app.generation.intent import detect_intent
from app.generation.pipeline import GenerationPipeline
from app.generation.prompt import build_messages


def _msgs(question: str, sources: list[dict]) -> str:
    messages = build_messages(question, [], sources)
    assert isinstance(messages, list)
    return messages[-1]["content"] + "\n" + messages[0]["content"]


def test_case1_multi_module_architecture_grouping():
    sources = [
        {"document_id": "d1", "source_name": "s.md", "section": "前端", "content": "前端采用 Vue 3。", "score": 0.9},
        {"document_id": "d1", "source_name": "s.md", "section": "业务后端", "content": "后端使用 NestJS。", "score": 0.88},
        {"document_id": "d1", "source_name": "s.md", "section": "RAG", "content": "RAG 服务由 FastAPI 构建。", "score": 0.86},
        {"document_id": "d1", "source_name": "s.md", "section": "存储", "content": "Qdrant 存储向量；PostgreSQL 存用户。", "score": 0.84},
        {"document_id": "d1", "source_name": "s.md", "section": "任务", "content": "Redis 管理任务状态。", "score": 0.8},
    ]
    user = _msgs("介绍一下系统架构", sources)
    assert detect_intent("介绍一下系统架构").kind == "architecture"
    assert "### 主题：" in user
    assert "自行决定" in user or "段落" in user or "列表" in user


def test_case2_causal_analysis_intent():
    sources = [
        {
            "document_id": "d1",
            "source_name": "why.md",
            "section": "检索",
            "content": "使用 RRF 融合 Dense 与 BM25，是因为原始分数不可直接相加。",
            "score": 0.9,
        },
        {
            "document_id": "d1",
            "source_name": "why.md",
            "section": "检索",
            "content": "RRF 按排名加权，可降低单路偏差。",
            "score": 0.8,
        },
    ]
    user = _msgs("为什么使用 RRF 融合？", sources)
    assert detect_intent("为什么使用 RRF 融合？").kind == "analysis"
    assert "原因" in user or "机制" in user


def test_case3_process_order_hint():
    sources = [
        {"document_id": "d1", "source_name": "p.md", "section": "入库", "content": "先解析文档。", "score": 0.9},
        {"document_id": "d1", "source_name": "p.md", "section": "入库", "content": "再切分并 Embedding。", "score": 0.85},
        {"document_id": "d1", "source_name": "p.md", "section": "入库", "content": "最后写入 Qdrant。", "score": 0.8},
    ]
    user = _msgs("入库流程是怎样的？", sources)
    assert detect_intent("入库流程是怎样的？").kind == "process"
    assert "有序" in user or "先后" in user or "执行" in user


def test_case4_duplicate_merge_in_context():
    sources = [
        {"document_id": "d1", "source_name": "a.md", "section": "A", "content": "Embedding 使用 bge-m3，维度 1024。", "score": 0.9},
        {"document_id": "d1", "source_name": "a.md", "section": "A", "content": "Embedding 使用 bge-m3，维度 1024。", "score": 0.88},
        {"document_id": "d1", "source_name": "a.md", "section": "A", "content": "Embedding 使用 bge-m3，维度 1024。", "score": 0.7},
    ]
    pack = prepare_sources(sources, near_dup_threshold=0.85)
    assert pack["stats"]["output"] == 1
    assert pack["dropped"] == 2


def test_case5_insufficient_sources_refuse():
    pipeline = GenerationPipeline(ollama=None)  # type: ignore[arg-type]
    prepared = pipeline.prepare("火星上的部署手册在哪？", [], [])
    assert prepared["refuse"] is True
    assert "无法给出有依据" in str(prepared["answer"])


def test_case6_conflict_preserved():
    sources = [
        {"document_id": "d1", "source_name": "a.md", "section": "模型", "content": "默认聊天模型是 qwen2.5:3b。", "score": 0.9},
        {"document_id": "d2", "source_name": "b.md", "section": "模型", "content": "默认聊天模型是 qwen3.5:9b。", "score": 0.88},
    ]
    user = _msgs("默认聊天模型是什么？", sources)
    assert "qwen2.5:3b" in user and "qwen3.5:9b" in user
    assert "冲突" in user  # system prompt reminder present in combined helper? 
    # system is separate; ensure build keeps both facts in user context
    messages = build_messages("默认聊天模型是什么？", [], sources)
    assert isinstance(messages, list)
    assert "冲突" in messages[0]["content"]


def test_case7_technical_details_kept():
    sources = [
        {
            "document_id": "d1",
            "source_name": "api.md",
            "section": "接口",
            "content": "调用 POST /v1/chat，请求头需要 X-Internal-Token；默认端口 8010；模型 qwen3.5:9b。",
            "score": 0.9,
            "chunk_id": "api1",
        }
    ]
    user = _msgs("生成接口怎么调？", sources)
    assert "POST /v1/chat" in user
    assert "X-Internal-Token" in user
    assert "8010" in user
    assert "qwen3.5:9b" in user


def test_case8_simple_fact_intent():
    intent = detect_intent("向量维度是多少？")
    assert intent.kind in {"fact", "concept"}
    user = _msgs(
        "向量维度是多少？",
        [{"document_id": "d1", "source_name": "e.md", "section": "向量", "content": "Dense 维度为 1024。", "score": 0.9}],
    )
    assert "一两句" in user or "直接" in user or intent.kind == "fact"
