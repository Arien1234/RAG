from app.retrieval.bm25 import bm25_rank
from app.retrieval.dedupe import dedupe_candidates
from app.retrieval.models import Candidate
from app.retrieval.rrf import reciprocal_rank_fusion


def _cand(key: str, content: str, document_id: str = "d1") -> Candidate:
    return Candidate(
        key=key,
        document_id=document_id,
        source_name="demo.md",
        content=content,
        chunk_id=key,
    )


def test_rrf_prefers_items_ranked_high_in_multiple_lists():
    dense = [_cand("a", "alpha"), _cand("b", "beta"), _cand("c", "gamma")]
    bm25 = [_cand("b", "beta"), _cand("a", "alpha"), _cand("d", "delta")]
    fused = reciprocal_rank_fusion({"dense": dense, "bm25": bm25}, k=60)
    assert fused[0].key == "a" or fused[0].key == "b"
    assert {item.key for item in fused} == {"a", "b", "c", "d"}
    assert all(item.fused_score > 0 for item in fused)
    assert "dense" in fused[0].sources or "bm25" in fused[0].sources


def test_bm25_ranks_overlapping_terms_higher():
    pool = [
        _cand("1", "苹果公司发布新款手机"),
        _cand("2", "今日天气晴朗适合出行"),
        _cand("3", "手机拍照与苹果生态结合"),
    ]
    ranked = bm25_rank("苹果 手机", pool)
    assert ranked
    assert ranked[0].key in {"1", "3"}
    assert ranked[0].scores["bm25"] > 0


def test_dedupe_removes_near_duplicates():
    items = [
        _cand("1", "向量检索提升召回率"),
        _cand("2", "向量检索提升召回率"),
        _cand("3", "重排序可以提升精确率"),
    ]
    kept = dedupe_candidates(items)
    assert len(kept) == 2
    assert kept[0].key == "1"
    assert kept[1].key == "3"
