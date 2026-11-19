from app.text_processing import chunk_text, keyword_score


def test_chunk_keeps_short_text() -> None:
    assert chunk_text("检索增强生成。", 700, 100) == ["检索增强生成。"]


def test_chunk_overlaps_long_text() -> None:
    text = "资料。" * 500
    chunks = chunk_text(text, 120, 20)
    assert len(chunks) > 2
    assert all(len(chunk) <= 120 for chunk in chunks)


def test_keyword_score_matches_chinese() -> None:
    score = keyword_score("什么是检索增强生成", "检索增强生成会先检索资料，再生成回答。")
    assert score > 0.4
