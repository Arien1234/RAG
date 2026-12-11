from __future__ import annotations

from pathlib import Path

from app.config import settings
from app.core.logging import get_logger
from app.parsers.base import BaseParser, ParseError
from app.structure.elements import Document, Element
from app.structure.hierarchy import assign_hierarchy
from app.text_processing import normalize

logger = get_logger(__name__)


class DoclingParser(BaseParser):
    """Optional Docling backend. Disabled by default on CPU-only hosts."""

    name = "docling"
    extensions = (".pdf", ".docx", ".pptx", ".html", ".htm", ".md", ".markdown")

    def available(self) -> bool:
        if not settings.docling_enabled:
            return False
        try:
            import docling  # noqa: F401

            return True
        except Exception:
            return False

    def parse(self, path: Path, *, document_id: str = "", source: str = "") -> Document:
        if not settings.docling_enabled:
            raise ParseError("Docling 未启用（DOCLING_ENABLED=false）", parser=self.name)
        try:
            from docling.document_converter import DocumentConverter
        except Exception as error:
            raise ParseError(f"Docling 未安装或不可用：{error}", parser=self.name, cause=error) from error

        try:
            converter = DocumentConverter()
            result = converter.convert(str(path))
            markdown = result.document.export_to_markdown()
        except Exception as error:
            raise ParseError(f"Docling 转换失败：{error}", parser=self.name, cause=error) from error

        markdown = normalize(markdown or "")
        if not markdown:
            raise ParseError("Docling 未产出可读文本", parser=self.name)

        from app.parsers.markdown_parser import parse_markdown

        elements = parse_markdown(markdown, parser="docling")
        if not elements:
            raise ParseError("Docling 结果无法结构化", parser=self.name)

        for element in elements:
            element.parser = "docling"
            element.confidence = min(element.confidence, 0.9)

        document = Document(
            document_id=document_id or path.stem,
            filename=path.name,
            file_type=path.suffix.lower().lstrip(".") or "unknown",
            source=source or str(path),
            elements=assign_hierarchy(elements),
            warnings=["内容经 Docling 转为 Markdown 后再结构化，版式细节可能有损"],
            metadata={"parser": self.name, "engine": "docling"},
        )
        document.ensure_title()
        logger.info("docling parsed %s elements=%s", path.name, len(document.elements))
        return document
