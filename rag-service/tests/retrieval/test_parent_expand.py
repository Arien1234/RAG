import json
from pathlib import Path

from app.retrieval.models import Candidate
from app.retrieval.parent_expand import expand_with_parents


def test_expand_with_parents_uses_preview_parent(tmp_path, monkeypatch):
    monkeypatch.setattr(
        "app.retrieval.parent_expand.settings",
        type("S", (), {"processed": tmp_path})(),
    )
    document_id = "22222222-2222-2222-2222-222222222222"
    preview = {
        "chunks": [
            {
                "chunkId": "parent-1",
                "role": "parent",
                "content": "完整章节：安装步骤一与步骤二的详细说明。",
                "section": "安装",
                "page": 1,
            },
            {
                "chunkId": "child-1",
                "role": "child",
                "parentId": "parent-1",
                "content": "步骤一",
            },
        ]
    }
    (Path(tmp_path) / f"{document_id}.json").write_text(json.dumps(preview, ensure_ascii=False), encoding="utf-8")
    child = Candidate(
        key="child-1",
        document_id=document_id,
        source_name="guide.md",
        content="步骤一",
        chunk_id="child-1",
        parent_id="parent-1",
        section="安装",
    )
    expanded = expand_with_parents([child])
    assert len(expanded) == 1
    assert "完整章节" in expanded[0].content
    assert expanded[0].chunk_id == "child-1"
    assert expanded[0].scores.get("parent_expanded") == 1.0
