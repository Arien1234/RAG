from pathlib import Path

from app.indexing.hashing import chunks_content_hash, file_content_hash, text_content_hash
from app.indexing.version import default_meta, model_changed


def test_hashes_are_stable():
    assert text_content_hash("abc") == text_content_hash("abc")
    assert chunks_content_hash([{"body": "a"}, {"body": "b"}]) == chunks_content_hash(
        [{"content": "a"}, {"body": "b"}]
    )


def test_file_hash_fixture():
    path = Path(__file__).resolve().parents[1] / "fixtures" / "sample.md"
    digest = file_content_hash(path)
    assert len(digest) == 64
    assert digest == file_content_hash(path)


def test_default_meta_has_version_fields():
    meta = default_meta()
    assert "index_version" in meta
    assert "embed_model" in meta
    assert isinstance(model_changed(meta), bool)
