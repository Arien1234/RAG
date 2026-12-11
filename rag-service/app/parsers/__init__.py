from __future__ import annotations

from pathlib import Path

from charset_normalizer import from_bytes

from app.config import settings
from app.core.logging import get_logger
from app.parsers.base import BaseParser, ParseError
from app.parsers.docling_parser import DoclingParser
from app.parsers.excel_parser import ExcelParser
from app.parsers.html_parser import HtmlParser, load_url_document, parse_html, parse_url
from app.parsers.markdown_parser import MarkdownParser
from app.parsers.pdf_parser import PdfParser
from app.parsers.ppt_parser import PptParser
from app.parsers.text_parser import CsvParser, TextParser
from app.parsers.word_parser import WordParser
from app.structure.elements import Document
from app.structure.hierarchy import assign_hierarchy

logger = get_logger(__name__)

PARSERS: list[BaseParser] = [
    PdfParser(),
    WordParser(),
    ExcelParser(),
    PptParser(),
    MarkdownParser(),
    TextParser(),
    CsvParser(),
    HtmlParser(),
]

PARSER_BY_EXT: dict[str, BaseParser] = {}
for _parser in PARSERS:
    for ext in _parser.extensions:
        PARSER_BY_EXT[ext] = _parser


def read_text(path: Path) -> str:
    match = from_bytes(path.read_bytes()).best()
    if match is None:
        return path.read_text(encoding="utf-8", errors="replace")
    return str(match)


def supported_extensions() -> list[str]:
    return sorted(PARSER_BY_EXT)


def get_parser(suffix: str) -> BaseParser | None:
    return PARSER_BY_EXT.get(suffix.lower())


def load_document(path: Path, *, document_id: str = "", source: str = "") -> Document:
    path = Path(path)
    suffix = path.suffix.lower()
    if not path.is_file():
        raise ParseError(f"文件不存在：{path}", parser="registry")

    if suffix in {".ppt", ".xls"}:
        raise ParseError(
            f"暂不支持旧版二进制格式 {suffix}，请另存为 .pptx / .xlsx 后上传",
            parser="registry",
        )

    parser = get_parser(suffix)
    if parser is None:
        raise ParseError(f"暂不支持这个文件类型：{suffix or '(无扩展名)'}", parser="registry")

    docling = DoclingParser()
    if (
        settings.docling_enabled
        and suffix in docling.extensions
        and docling.available()
        and suffix in {".pdf", ".docx", ".pptx"}
    ):
        try:
            document = docling.parse(path, document_id=document_id, source=source or str(path))
            document = _maybe_caption_images(document, path)
            logger.info("parsed %s via docling elements=%s", path.name, len(document.elements))
            return document
        except Exception as error:
            logger.warning("docling failed for %s: %s; falling back to %s", path.name, error, parser.name)

    try:
        document = parser.parse(path, document_id=document_id, source=source or str(path))
    except ParseError:
        raise
    except Exception as error:
        raise ParseError(f"{parser.name} 解析失败：{error}", parser=parser.name, cause=error) from error

    if not document.elements:
        raise ParseError("解析结果为空", parser=parser.name)

    document = _maybe_caption_images(document, path)
    document.elements = [
        item
        for item in document.elements
        if not (item.metadata or {}).get("awaiting_vision")
    ]

    if not any(item.text.strip() for item in document.elements):
        raise ParseError(
            "解析结果为空（含图片理解后仍无可用文字）。可检查 Ollama 视觉模型是否已拉取。",
            parser=parser.name,
        )

    logger.info(
        "parsed %s via %s elements=%s warnings=%s",
        path.name,
        document.metadata.get("engine") or parser.name,
        len(document.elements),
        len(document.warnings),
    )
    return document


def _maybe_caption_images(document: Document, path: Path) -> Document:
    if not settings.vision_caption_enabled:
        return document
    try:
        from app.vision import enrich_document_images

        return enrich_document_images(document, path)
    except Exception as error:
        logger.warning("vision enrich skipped for %s: %s", path.name, error)
        document.warnings.append(f"图片理解跳过：{error}")
        return document


def parse_file(path: Path):
    """Backward-compatible helper used by ingest/chunking."""
    return load_document(path).elements


def recognize_url(url: str):
    return assign_hierarchy(parse_url(url))


__all__ = [
    "ParseError",
    "load_document",
    "load_url_document",
    "parse_file",
    "parse_html",
    "parse_url",
    "recognize_url",
    "read_text",
    "supported_extensions",
    "get_parser",
]
