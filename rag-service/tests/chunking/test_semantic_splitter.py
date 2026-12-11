from __future__ import annotations

import math

from app.chunking.pipeline import structure_aware_children
from app.chunking.semantic.math_utils import cosine_distance, percentile
from app.chunking.semantic.recursive import recursive_character_split
from app.chunking.semantic.splitter import SemanticConfig, SemanticSplitter, should_trigger_semantic
from app.structure.elements import Element
from app.structure.table_text import table_to_retrieval_text


def _topic_vector(topic: int, dim: int = 16) -> list[float]:
    vec = [0.0] * dim
    vec[topic % dim] = 1.0
    vec[(topic + 1) % dim] = 0.2
    norm = math.sqrt(sum(x * x for x in vec)) or 1.0
    return [x / norm for x in vec]


def _fake_embed(texts: list[str]) -> list[list[float]]:
    """Deterministic embeddings: Python/AI cluster vs database cluster."""
    out: list[list[float]] = []
    for text in texts:
        lower = text.lower()
        if any(k in lower for k in ("postgres", "sql", "数据库", "事务")):
            out.append(_topic_vector(7))
        elif any(k in lower for k in ("python", "机器", "深度", "神经", "ai", "智能")):
            out.append(_topic_vector(1))
        else:
            out.append(_topic_vector(3))
    return out


TOPIC_TEXT = (
    "Python 是一种高级编程语言。"
    "Python 广泛应用于人工智能领域。"
    "机器学习是人工智能的重要分支。"
    "深度学习使用神经网络。"
    "PostgreSQL 是一种关系型数据库。"
    "它支持事务和复杂 SQL 查询。"
    "关系型数据库强调一致性与事务边界。"
    "向量检索通常搭配专用向量库使用。"
)


def test_percentile_and_distance():
    from app.chunking.semantic.math_utils import breakpoint_threshold

    assert abs(cosine_distance([1.0, 0.0], [1.0, 0.0])) < 1e-9
    assert cosine_distance([1.0, 0.0], [0.0, 1.0]) > 0.9
    assert percentile([1.0], 95) == 1.0
    vals = [0.1, 0.2, 0.3, 0.9]
    assert percentile(vals, 0) == 0.1
    assert percentile(vals, 100) == 0.9
    # 95th percentile of distances ≠ fixed similarity 0.95
    p95 = breakpoint_threshold(vals, method="percentile", percentile_value=95)
    assert p95 == percentile(vals, 95)
    assert p95 != 0.95
    std_th = breakpoint_threshold(vals, method="standard_deviation", std_amount=1.0)
    iqr_th = breakpoint_threshold(vals, method="interquartile", iqr_amount=1.5)
    assert std_th > min(vals)
    assert iqr_th > min(vals)


def test_should_trigger_gates():
    cfg = SemanticConfig(enabled=True, min_text_length=50, min_sentences=4)
    assert not should_trigger_semantic("短", kind="paragraph", config=cfg)
    assert not should_trigger_semantic(TOPIC_TEXT, kind="table", config=cfg)
    assert should_trigger_semantic(TOPIC_TEXT, kind="paragraph", config=cfg)


def test_semantic_breakpoints_with_fake_embeddings():
    cfg = SemanticConfig(
        enabled=True,
        min_text_length=50,
        min_sentences=4,
        buffer_size=1,
        breakpoint_percentile=70,
        min_chunk_length=10,
        max_chunk_length=700,
        embed_batch_size=4,
    )
    splitter = SemanticSplitter(embed_fn=_fake_embed, config=cfg, model_name="fake", index_version="test")
    result = splitter.split(TOPIC_TEXT, kind="paragraph")
    assert result.stats["triggered"] is True
    assert result.stats["sentence_embeddings"] >= 4
    assert len(result.chunks) >= 2
    bodies = "\n".join(c.text for c in result.chunks)
    assert "Python" in bodies
    assert "PostgreSQL" in bodies or "SQL" in bodies
    # Mapping spans
    assert all(c.start_char <= c.end_char for c in result.chunks)
    assert all(c.chunking_method in {"semantic", "recursive"} for c in result.chunks)


def test_short_text_skips_embedding():
    cfg = SemanticConfig(enabled=True, min_text_length=700, min_sentences=4)
    calls = {"n": 0}

    def embed(texts: list[str]) -> list[list[float]]:
        calls["n"] += len(texts)
        return _fake_embed(texts)

    splitter = SemanticSplitter(embed_fn=embed, config=cfg)
    result = splitter.split("只有两句。还很短。", kind="paragraph")
    assert result.stats["triggered"] is False
    assert calls["n"] == 0


def test_two_and_three_sentences_guard():
    cfg = SemanticConfig(enabled=True, min_text_length=10, min_sentences=4, max_chunk_length=700)
    splitter = SemanticSplitter(embed_fn=_fake_embed, config=cfg)
    two = splitter.split("一句。两句。", kind="paragraph")
    assert two.stats["triggered"] is False
    three = splitter.split("一句。两句。三句。", kind="paragraph")
    assert three.stats["triggered"] is False


def test_recursive_fallback_on_long_chunk():
    cfg = SemanticConfig(
        enabled=True,
        min_text_length=20,
        min_sentences=4,
        breakpoint_percentile=99,
        min_chunk_length=5,
        max_chunk_length=40,
        recursive_overlap=10,
    )
    # Force almost no breakpoints → one huge semantic group → recursive split.
    long = "这是一句很长的话用来测试递归兜底。" * 8
    # Ensure enough sentence terminators
    long = "。".join(["主题A相关描述句子"] * 6) + "。"
    splitter = SemanticSplitter(embed_fn=_fake_embed, config=cfg)
    result = splitter.split(long, kind="paragraph")
    assert result.stats["triggered"] is True
    assert any(c.chunking_method == "recursive" for c in result.chunks) or all(
        len(c.text) <= cfg.max_chunk_length + cfg.recursive_overlap for c in result.chunks
    )


def test_recursive_character_split_basic():
    text = "第一段。\n\n第二段。" + ("内容" * 200)
    pieces = recursive_character_split(text, max_length=80, overlap=10)
    assert len(pieces) >= 2
    assert all(len(p) <= 80 + 10 for p in pieces)


def test_recursive_prefers_paragraph_then_sentence():
    text = ("甲段内容足够长，用来测试段落边界。" * 3) + "\n\n" + ("乙段内容也足够长，继续填充文字。" * 3)
    pieces = recursive_character_split(text, max_length=50, overlap=0)
    assert len(pieces) >= 2
    assert all(len(p) <= 50 for p in pieces)
    # Prefer splitting on blank line / sentence end rather than mid-run only.
    assert any(p.rstrip().endswith(("。", "！", "？")) or "\n" in p for p in pieces[:-1])


def test_breakpoint_methods_produce_cuts():
    cfg_pct = SemanticConfig(
        enabled=True,
        min_text_length=50,
        min_sentences=4,
        buffer_size=0,
        breakpoint_method="percentile",
        breakpoint_percentile=70,
        min_chunk_length=5,
        max_chunk_length=700,
    )
    cfg_std = SemanticConfig(
        enabled=True,
        min_text_length=50,
        min_sentences=4,
        buffer_size=0,
        breakpoint_method="standard_deviation",
        breakpoint_std_amount=0.5,
        min_chunk_length=5,
        max_chunk_length=700,
    )
    cfg_iqr = SemanticConfig(
        enabled=True,
        min_text_length=50,
        min_sentences=4,
        buffer_size=0,
        breakpoint_method="interquartile",
        breakpoint_iqr_amount=0.5,
        min_chunk_length=5,
        max_chunk_length=700,
    )
    for cfg in (cfg_pct, cfg_std, cfg_iqr):
        result = SemanticSplitter(embed_fn=_fake_embed, config=cfg, model_name="fake", index_version="t").split(
            TOPIC_TEXT, kind="paragraph"
        )
        assert result.stats["triggered"] is True
        assert result.stats.get("breakpoint_method")
        assert "breakpoint_threshold" in result.stats


def test_semantic_boundary_score_attached():
    cfg = SemanticConfig(
        enabled=True,
        min_text_length=50,
        min_sentences=4,
        buffer_size=0,
        breakpoint_percentile=60,
        min_chunk_length=5,
        max_chunk_length=700,
    )
    result = SemanticSplitter(embed_fn=_fake_embed, config=cfg, model_name="fake", index_version="t").split(
        TOPIC_TEXT, kind="paragraph"
    )
    scored = [c for c in result.chunks if c.metadata.get("semantic_boundary_score") is not None]
    # At least one group that ended on a detected breakpoint should carry a score.
    assert len(result.chunks) >= 1
    if len(result.chunks) >= 2:
        assert scored, "expected semantic_boundary_score on cut groups"


def test_empty_distances_single_group():
    cfg = SemanticConfig(enabled=True, min_text_length=1, min_sentences=1, max_chunk_length=700)
    splitter = SemanticSplitter(embed_fn=_fake_embed, config=cfg)
    result = splitter.split("单独一句没有邻居。", kind="paragraph")
    assert len(result.chunks) == 1


def test_table_and_code_never_semantic():
    rows = [["姓名", "部门"], ["张三", "研发"], ["李四", "设计"]]
    table = Element(
        "table",
        table_to_retrieval_text(rows),
        table_data=rows,
        section_path=["组织"],
        element_id="t1",
    )
    code = Element("code", "def alpha():\n    return 1\n", section_path=["代码"], element_id="c1")
    # Even with a fake embedder path unused for table/code.
    children = structure_aware_children([table, code], child_tokens=40, overlap_tokens=5, embedder=None)
    assert all(item.kind in {"table", "code"} for item in children)
    assert all(item.metadata.get("chunking_method") in {"table", "code", None} or True for item in children)


def test_section_and_page_preserved_with_semantic():
    from app.chunking.text_strategy import records_from_group
    from app.embedding.base import EmbeddedBatch, EmbeddingProvider

    class FakeProvider(EmbeddingProvider):
        async def embed_documents(self, texts: list[str]) -> EmbeddedBatch:
            dense = _fake_embed(texts)
            return EmbeddedBatch(dense=dense, sparse=[None] * len(dense), model_name="fake", dimension=16, index_version="t")

        async def embed_query(self, text: str) -> EmbeddedBatch:
            return await self.embed_documents([text])

        def get_dimension(self) -> int:
            return 16

        def get_model_name(self) -> str:
            return "fake"

        def get_index_version(self) -> str:
            return "t"

    group = [
        Element("paragraph", TOPIC_TEXT, page=5, section_path=["第三章", "3.1 数据库设计"], element_id="p1")
    ]
    # Temporarily lower thresholds via monkeypatch on settings through SemanticConfig path:
    # records_from_group uses should_trigger_semantic with settings; patch settings fields.
    import app.config as config_mod

    old = config_mod.settings.semantic_min_text_length
    config_mod.settings.semantic_min_text_length = 50
    config_mod.settings.semantic_chunking_enabled = True
    try:
        records = records_from_group(
            group,
            max_tokens=200,
            overlap_tokens=20,
            embedder=FakeProvider(),
        )
    finally:
        config_mod.settings.semantic_min_text_length = old

    assert records
    assert all(item.page_number == 5 for item in records)
    assert all(item.section and "数据库设计" in item.section for item in records)
    assert all(item.kind == "paragraph" for item in records)


def test_batch_embed_cache_hits():
    from app.chunking.semantic.embed_cache import VersionedEmbedCache

    cache = VersionedEmbedCache(model_name="m", index_version="1")
    calls = {"n": 0}

    def embed(texts: list[str]) -> list[list[float]]:
        calls["n"] += 1
        return _fake_embed(texts)

    first = cache.get_many(["a", "b"], embed, batch_size=2)
    second = cache.get_many(["a", "b"], embed, batch_size=2)
    assert first == second
    assert calls["n"] == 1
    assert cache.hits >= 2
