from app.generation.context import prepare_sources
from app.generation.intent import detect_intent
from app.generation.prompt import SYSTEM_PROMPT, build_messages


def test_detect_architecture_and_process():
    assert detect_intent("请介绍本系统的整体架构和技术栈").kind == "architecture"
    assert detect_intent("文档入库的处理流程是什么？").kind == "process"
    assert detect_intent("Vue 和 NestJS 有什么区别？").kind == "comparison"
    assert detect_intent("为什么使用 Qdrant？").kind == "analysis"
    assert detect_intent("Ollama 默认端口是多少？").kind in {"fact", "concept"}


def test_prepare_sources_dedupes_near_duplicates():
    sources = [
        {
            "document_id": "d1",
            "source_name": "a.md",
            "section": "架构 / 前端",
            "content": "前端采用 Vue 3 构建用户界面。",
            "score": 0.9,
            "chunk_id": "c1",
        },
        {
            "document_id": "d1",
            "source_name": "a.md",
            "section": "架构 / 前端",
            "content": "前端采用 Vue 3 构建用户界面。",
            "score": 0.8,
            "chunk_id": "c1-dup",
        },
        {
            "document_id": "d1",
            "source_name": "a.md",
            "section": "架构 / 后端",
            "content": "业务后端基于 NestJS 实现鉴权与知识库管理。",
            "score": 0.85,
            "chunk_id": "c2",
        },
        {
            "document_id": "d2",
            "source_name": "b.md",
            "section": "存储",
            "content": "PostgreSQL 保存用户与对话；Qdrant 保存向量。",
            "score": 0.7,
            "chunk_id": "c3",
        },
    ]
    pack = prepare_sources(sources)
    assert pack["stats"]["output"] == 3
    assert pack["dropped"] >= 1
    themes = [g["theme"] for g in pack["groups"]]
    assert "架构" in themes or any("架构" in t for t in themes) or "存储" in themes


def test_build_messages_groups_and_intent_guidance():
    sources = [
        {
            "document_id": "d1",
            "source_name": "arch.md",
            "section": "前端",
            "content": "前端采用 Vue 3。",
            "score": 0.9,
            "chunk_id": "c1",
        },
        {
            "document_id": "d1",
            "source_name": "arch.md",
            "section": "后端",
            "content": "业务后端使用 NestJS。",
            "score": 0.8,
            "chunk_id": "c2",
        },
        {
            "document_id": "d1",
            "source_name": "arch.md",
            "section": "RAG",
            "content": "RAG 服务由 FastAPI 构建，向量存于 Qdrant。",
            "score": 0.75,
            "chunk_id": "c3",
        },
    ]
    messages = build_messages("请介绍系统架构", [], sources)
    assert isinstance(messages, list)
    assert "自主决定" in SYSTEM_PROMPT or "改写表达" in SYSTEM_PROMPT
    user = messages[-1]["content"]
    assert "系统架构" in user or "写作" in user or "参考" in user
    assert "自行决定" in user or "Markdown" in user
    assert "### 主题：" in user
    assert "[1]" in user and "[2]" in user



def test_build_messages_keeps_conflict_docs_separate():
    sources = [
        {
            "document_id": "d1",
            "source_name": "old.md",
            "section": "模型",
            "content": "聊天模型使用 qwen2.5:3b。",
            "score": 0.9,
            "chunk_id": "a",
        },
        {
            "document_id": "d2",
            "source_name": "new.md",
            "section": "模型",
            "content": "聊天模型使用 qwen3.5:9b。",
            "score": 0.85,
            "chunk_id": "b",
        },
    ]
    pack = prepare_sources(sources)
    assert len(pack["sources"]) == 2
    messages = build_messages("当前聊天模型是什么？", [], sources, prepared=pack)
    assert isinstance(messages, list)
    text = messages[-1]["content"]
    assert "qwen2.5:3b" in text and "qwen3.5:9b" in text
    assert "冲突" in SYSTEM_PROMPT
