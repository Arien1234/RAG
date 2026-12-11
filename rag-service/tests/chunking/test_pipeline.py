from __future__ import annotations

from pathlib import Path

from app.chunking import chunk_document, count_tokens
from app.chunking.pipeline import structure_aware_children
from app.parsers.markdown_parser import parse_markdown
from app.structure.elements import Element
from app.structure.hierarchy import assign_hierarchy
from app.structure.table_text import table_to_retrieval_text


def test_count_tokens_mixed_language():
    assert count_tokens("你好世界") == 4
    assert count_tokens("hello world") >= 2


def test_parent_child_links_and_quality():
    paragraphs = "\n\n".join(
        f"这是第{index}段背景说明，用来验证父子切分与章节路径保留。" for index in range(1, 8)
    )
    elements = assign_hierarchy(
        parse_markdown(f"# 第一章\n\n## 背景\n\n{paragraphs}\n\n## 目标\n\n目标内容需要能被单独召回。\n")
    )
    result = chunk_document(elements, child_tokens=50, overlap_tokens=10, parent_tokens=400)
    children = result["children"]
    parents = result["parents"]
    assert children
    assert result["quality"]["stats"]["chunks_indexable"] == len(children)
    linked = [item for item in children if item.parent_id]
    assert linked, "expected multiple children under one parent section"
    parent_ids = {item.chunk_id for item in parents}
    assert all(item.parent_id in parent_ids for item in linked)
    assert any(item.heading_path == ["第一章", "背景"] for item in linked)


def test_table_strategy_repeats_header():
    rows = [
        ["姓名", "部门"],
        ["张三", "研发"],
        ["李四", "设计"],
        ["王五", "产品"],
    ]
    element = Element(
        "table",
        table_to_retrieval_text(rows),
        table_data=rows,
        section_path=["组织"],
        element_id="t1",
        metadata={"sheet": "员工"},
    )
    children = structure_aware_children([element], child_tokens=40, overlap_tokens=5)
    assert children
    assert all(item.kind == "table" for item in children)
    assert all("姓名" in item.body and "部门" in item.body for item in children)


def test_code_strategy_keeps_function_units():
    code = Element(
        "code",
        "def alpha():\n    return 1\n\ndef beta():\n    return 2\n",
        section_path=["代码"],
        element_id="c1",
    )
    children = structure_aware_children([code], child_tokens=30, overlap_tokens=5)
    assert children
    joined = "\n".join(item.body for item in children)
    assert "def alpha" in joined
    assert "def beta" in joined


def test_inspect_fixture_markdown():
    path = Path(__file__).resolve().parents[1] / "fixtures" / "sample.md"
    from app.parsers import load_document

    document = load_document(path)
    result = chunk_document(document.elements, child_tokens=120, overlap_tokens=20)
    assert result["quality"]["stats"]["coverage"] >= 0.7
    assert any(item.kind == "code" for item in result["children"])
    assert any(item.kind == "table" for item in result["children"])
