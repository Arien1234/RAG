from __future__ import annotations

from pathlib import Path

import pytest

from app.parsers import ParseError, load_document, supported_extensions

FIXTURES = Path(__file__).resolve().parents[1] / "fixtures"


def _require(name: str) -> Path:
    path = FIXTURES / name
    if not path.exists():
        pytest.skip(f"missing fixture {name}; run tests/fixtures/build_binary_fixtures.py")
    return path


def test_supported_extensions_include_office_and_pdf():
    exts = set(supported_extensions())
    assert {".pdf", ".docx", ".pptx", ".xlsx", ".md", ".html", ".csv", ".txt"} <= exts


def test_markdown_document_model():
    document = load_document(_require("sample.md"), document_id="md-1")
    assert document.file_type == "markdown"
    assert document.title
    types = {item.type for item in document.elements}
    assert {"heading", "paragraph", "list", "code", "table"} <= types
    table = next(item for item in document.elements if item.type == "table")
    assert table.table_data
    assert "Recall@5" in table.text


def test_txt_and_csv_and_html():
    txt = load_document(_require("sample.txt"))
    assert any(item.type == "heading" for item in txt.elements)

    csv_doc = load_document(_require("sample.csv"))
    assert csv_doc.elements[0].type == "table"
    assert "张三" in csv_doc.elements[0].text
    assert csv_doc.elements[0].table_data

    html = load_document(_require("sample.html"))
    assert html.title
    assert any(item.type == "paragraph" and "HTML 解析" in item.text for item in html.elements)


def test_docx_xlsx_pptx_pdf():
    docx = load_document(_require("sample.docx"))
    assert any(item.type == "heading" and "Word" in item.text for item in docx.elements)
    assert any(item.type == "table" and item.table_data for item in docx.elements)

    xlsx = load_document(_require("sample.xlsx"))
    assert xlsx.metadata.get("sheet_count") == 2
    tables = [item for item in xlsx.elements if item.type == "table"]
    assert tables
    assert "工作表: 员工" in tables[0].text
    assert "工号: 1001" in tables[0].text

    pptx = load_document(_require("sample.pptx"))
    assert any(item.page == 1 for item in pptx.elements)
    assert any(item.type == "table" for item in pptx.elements)

    pdf = load_document(_require("sample.pdf"))
    assert pdf.metadata.get("engine") in {"pymupdf", "pypdf"}
    assert any("PyMuPDF" in item.text or "解析" in item.text for item in pdf.elements)


def test_unsupported_extension_has_reason():
    path = FIXTURES / "nope.bin"
    path.write_bytes(b"not-a-real-file")
    with pytest.raises(ParseError) as caught:
        load_document(path)
    assert "暂不支持" in caught.value.message
    path.unlink(missing_ok=True)


def test_legacy_office_rejected():
    path = FIXTURES / "legacy.ppt"
    path.write_bytes(b"legacy")
    with pytest.raises(ParseError) as caught:
        load_document(path)
    assert ".pptx" in caught.value.message
    path.unlink(missing_ok=True)
