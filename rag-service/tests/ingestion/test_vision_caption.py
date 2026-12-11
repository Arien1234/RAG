from pathlib import Path

from app.structure.elements import Document, Element
from app.vision.caption import enrich_document_images


def test_enrich_injects_caption_paragraphs(monkeypatch, tmp_path):
    monkeypatch.setattr("app.vision.caption.settings.vision_caption_enabled", True)
    monkeypatch.setattr("app.vision.caption.settings.vision_max_images_per_doc", 4)
    monkeypatch.setattr("app.vision.caption.settings.ollama_vision_model", "qwen2.5vl:7b")
    monkeypatch.setattr("app.vision.status.resolve_vision_model", lambda installed=None: "qwen2.5vl:7b")
    monkeypatch.setattr(
        "app.vision.status.describe_vision_status",
        lambda installed=None: {
            "enabled": True,
            "model": "qwen2.5vl:7b",
            "matched": "qwen2.5vl:7b",
            "available": True,
            "message": "ok",
        },
    )

    png = tmp_path / "a.pdf"
    png.write_bytes(b"%PDF-1.4 fake")

    document = Document(
        document_id="d1",
        filename="a.pdf",
        file_type="pdf",
        elements=[Element("paragraph", "正文段落", page=1)],
    )

    monkeypatch.setattr(
        "app.vision.caption._extract_images",
        lambda path, file_type: [
            {"bytes": b"x" * 1200, "mime": "image/png", "page": 1, "index": "p1-0"}
        ],
    )
    monkeypatch.setattr(
        "app.vision.caption.caption_image_bytes",
        lambda data, mime="image/png", model=None: ("图中写着：安装步骤一", True),
    )

    enriched = enrich_document_images(document, Path(png))
    assert any("【图片转写】" in item.text and "安装步骤一" in item.text for item in enriched.elements)
    assert enriched.metadata.get("vision_captions") == 1


def test_enrich_aborts_after_consecutive_caption_failures(monkeypatch, tmp_path):
    monkeypatch.setattr("app.vision.caption.settings.vision_caption_enabled", True)
    monkeypatch.setattr("app.vision.caption.settings.vision_max_images_per_doc", 8)
    monkeypatch.setattr("app.vision.caption.settings.ollama_vision_model", "qwen2.5vl:7b")
    monkeypatch.setattr("app.vision.status.resolve_vision_model", lambda installed=None: "qwen2.5vl:7b")
    monkeypatch.setattr(
        "app.vision.status.describe_vision_status",
        lambda installed=None: {
            "enabled": True,
            "model": "qwen2.5vl:7b",
            "matched": "qwen2.5vl:7b",
            "available": True,
            "message": "ok",
        },
    )
    calls = {"n": 0}

    def always_fail(*_args, **_kwargs):
        calls["n"] += 1
        return "", False

    monkeypatch.setattr(
        "app.vision.caption._extract_images",
        lambda path, file_type: [
            {"bytes": b"x" * 1200, "mime": "image/png", "page": i, "index": f"p{i}"} for i in range(1, 6)
        ],
    )
    monkeypatch.setattr("app.vision.caption.caption_image_bytes", always_fail)
    path = tmp_path / "deck.pptx"
    path.write_bytes(b"x")
    document = Document(document_id="d1", filename="deck.pptx", file_type="pptx", elements=[])
    enriched = enrich_document_images(document, path)
    assert calls["n"] == 2
    assert any("连续失败" in tip for tip in enriched.warnings)


def test_enrich_disabled_is_noop(monkeypatch, tmp_path):
    monkeypatch.setattr("app.vision.caption.settings.vision_caption_enabled", False)
    path = tmp_path / "a.pdf"
    path.write_bytes(b"x")
    document = Document(document_id="d1", filename="a.pdf", file_type="pdf", elements=[])
    assert enrich_document_images(document, path) is document


def test_enrich_skips_when_vision_model_missing(monkeypatch, tmp_path):
    monkeypatch.setattr("app.vision.caption.settings.vision_caption_enabled", True)
    monkeypatch.setattr("app.vision.caption.settings.ollama_vision_model", "qwen2.5vl:7b")
    monkeypatch.setattr("app.vision.status.resolve_vision_model", lambda installed=None: None)
    monkeypatch.setattr(
        "app.vision.status.describe_vision_status",
        lambda installed=None: {
            "enabled": True,
            "model": "qwen2.5vl:7b",
            "matched": None,
            "available": False,
            "message": "未识别到图片处理模型",
        },
    )
    called = {"extract": False}

    def boom(*_args, **_kwargs):
        called["extract"] = True
        return [{"bytes": b"x" * 1200, "mime": "image/png", "page": 1, "index": "p1"}]

    monkeypatch.setattr("app.vision.caption._extract_images", boom)
    path = tmp_path / "a.pdf"
    path.write_bytes(b"x")
    document = Document(
        document_id="d1",
        filename="a.pdf",
        file_type="pdf",
        elements=[Element("paragraph", "正文", page=1)],
    )
    enriched = enrich_document_images(document, path)
    assert called["extract"] is False
    assert enriched.metadata.get("vision_skipped") is True
    assert any("未识别到图片处理模型" in tip for tip in enriched.warnings)
