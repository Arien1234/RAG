from __future__ import annotations

from pathlib import Path

from app.parsers.base import BaseParser, ParseError
from app.structure.elements import Document, Element
from app.structure.hierarchy import assign_hierarchy
from app.web.extract import elements_from_html, page_from_html
from app.web.fetch import fetch_html


class HtmlParser(BaseParser):
    name = "html"
    extensions = (".html", ".htm")

    def parse(self, path: Path, *, document_id: str = "", source: str = "") -> Document:
        raw = path.read_text(encoding="utf-8", errors="replace")
        elements = parse_html(raw, url=source or None)
        document = Document(
            document_id=document_id or path.stem,
            filename=path.name,
            file_type="html",
            source=source or str(path),
            elements=assign_hierarchy(elements),
            metadata={"parser": self.name},
        )
        document.ensure_title()
        return document


def parse_html(raw: str, url: str | None = None) -> list[Element]:
    elements = elements_from_html(raw, url)
    if not any(element.text.strip() for element in elements):
        raise ParseError("没有提取到网页正文", parser="html")
    return elements


def parse_url(url: str) -> list[Element]:
    downloaded, final_url = fetch_html(url)
    return page_from_html(downloaded, final_url).elements


def load_url_document(url: str, *, document_id: str = "") -> Document:
    downloaded, final_url = fetch_html(url)
    page = page_from_html(downloaded, final_url)
    if not any(element.text.strip() for element in page.elements):
        raise ParseError("没有提取到网页正文", parser="web")
    document = Document(
        document_id=document_id or "web",
        filename=final_url,
        file_type="html",
        title=getattr(page, "title", "") or final_url,
        source=final_url,
        elements=assign_hierarchy(page.elements),
        metadata={
            "parser": "web",
            "url": final_url,
            "content_hash": page.content_hash,
            "crawled_at": page.crawled_at,
            "canonical_url": page.canonical_url,
        },
    )
    document.ensure_title()
    return document
