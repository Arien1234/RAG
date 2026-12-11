from app.embedding.sparse_lexical import encode_sparse, tokenize


def test_tokenize_mixed_text():
    tokens = tokenize("BGE-M3 向量检索 hello")
    assert "hello" in tokens
    assert "bge" in tokens or "m3" in tokens
    assert any("\u4e00" <= ch <= "\u9fff" for token in tokens for ch in token)


def test_encode_sparse_normalized():
    sparse = encode_sparse("本地知识库检索系统 本地知识库")
    assert sparse is not None
    assert sparse.indices
    assert len(sparse.indices) == len(sparse.values)
    assert abs(sum(v * v for v in sparse.values) - 1.0) < 1e-5
