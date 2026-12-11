import asyncio

from app.generation.citations import strip_invalid_citations, validate_citations
from app.generation.pipeline import GenerationPipeline
from app.generation.prompt import REFUSE_NO_SOURCES, build_messages
from app.generation.refuse import should_refuse


def test_build_messages_refuses_without_sources():
    result = build_messages("怎么安装？", [], [])
    assert result == REFUSE_NO_SOURCES


def test_build_messages_includes_numbered_sources_and_history():
    sources = [
        {
            "document_id": "d1",
            "source_name": "guide.md",
            "page_number": 2,
            "section": "安装",
            "content": "先安装依赖，再执行启动命令。",
            "chunk_id": "c1",
        }
    ]
    history = [
        {"role": "user", "content": "你好"},
        {"role": "assistant", "content": "你好，请提问。"},
        {"role": "user", "content": "上一问"},
        {"role": "assistant", "content": "上一答"},
    ]
    messages = build_messages("安装步骤？", history, sources, history_turns=1)
    assert isinstance(messages, list)
    assert messages[0]["role"] == "system"
    assert "[编号]" in messages[0]["content"] or "引用" in messages[0]["content"]
    # history_turns=1 keeps last 2 messages
    assert messages[1]["content"] == "上一问"
    assert messages[2]["content"] == "上一答"
    assert "[1] guide.md" in messages[-1]["content"]
    assert "chunk=c1" in messages[-1]["content"]


def test_should_refuse_on_low_score():
    refuse, message = should_refuse([{"score": 0.05}], min_source_score=0.2)
    assert refuse is True
    assert "相关度不足" in message


def test_validate_citations_maps_to_sources():
    sources = [
        {"document_id": "d1", "source_name": "a.md", "content": "安装依赖后启动服务。", "chunk_id": "c1"},
        {"document_id": "d2", "source_name": "b.md", "content": "配置环境变量。", "chunk_id": "c2"},
    ]
    answer = "先安装依赖后启动服务。[1] 然后配置环境变量。[2]"
    report = validate_citations(answer, sources)
    assert report["cited_indices"] == [1, 2]
    assert report["invalid_indices"] == []
    assert report["grounded"] is True
    assert report["mapped"][0]["chunk_id"] == "c1"
    assert "安装依赖" in report["mapped"][0]["excerpt"]


def test_validate_citations_flags_invalid_and_strip():
    sources = [{"document_id": "d1", "source_name": "a.md", "content": "只有这一段。"}]
    answer = "根据资料可以启动。[1] 额外胡编一句。[9]"
    report = validate_citations(answer, sources, require_overlap=False)
    assert report["invalid_indices"] == [9]
    assert report["grounded"] is False
    cleaned = strip_invalid_citations(answer, report["invalid_indices"])
    assert "[9]" not in cleaned
    assert "[1]" in cleaned


def test_pipeline_refuse_stream_without_llm():
    class Boom:
        async def chat_stream(self, messages):
            raise AssertionError("LLM should not be called on refuse")
            yield ""  # pragma: no cover

    async def collect():
        pipeline = GenerationPipeline(Boom())  # type: ignore[arg-type]
        return [event async for event in pipeline.generate_stream("问题", [], [])]

    events = asyncio.run(collect())
    assert events[0]["type"] == "delta"
    assert "无法给出有依据" in events[0]["text"]
    assert events[-1]["type"] == "meta"
    assert events[-1]["refuse"] is True
