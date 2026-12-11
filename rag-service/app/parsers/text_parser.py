from __future__ import annotations

import csv
import io
from pathlib import Path

from app.parsers.base import BaseParser, ParseError
from app.structure.elements import Document, Element
from app.structure.heading import heading_level
from app.structure.hierarchy import assign_hierarchy
from app.structure.table_text import table_to_retrieval_text
from app.text_processing import normalize


class TextParser(BaseParser):
    name = "text"
    extensions = (".txt",)

    def parse(self, path: Path, *, document_id: str = "", source: str = "") -> Document:
        text = path.read_text(encoding="utf-8", errors="replace")
        elements = parse_plain(text, parser=self.name)
        if not elements:
            raise ParseError("TXT 文件为空", parser=self.name)
        document = Document(
            document_id=document_id or path.stem,
            filename=path.name,
            file_type="txt",
            source=source or str(path),
            elements=assign_hierarchy(elements),
            metadata={"parser": self.name},
        )
        document.ensure_title()
        return document


class CsvParser(BaseParser):
    name = "csv"
    extensions = (".csv",)

    def parse(self, path: Path, *, document_id: str = "", source: str = "") -> Document:
        from charset_normalizer import from_bytes

        match = from_bytes(path.read_bytes()).best()
        text = str(match) if match is not None else path.read_text(encoding="utf-8", errors="replace")
        elements = parse_csv(text)
        if not elements:
            raise ParseError("CSV 中没有可用内容", parser=self.name)
        document = Document(
            document_id=document_id or path.stem,
            filename=path.name,
            file_type="csv",
            source=source or str(path),
            elements=assign_hierarchy(elements),
            metadata={"parser": self.name},
        )
        document.ensure_title()
        return document


def parse_plain(text: str, parser: str = "text") -> list[Element]:
    elements: list[Element] = []
    for block in normalize(text).split("\n\n"):
        content = block.strip()
        if not content:
            continue
        first, _, rest = content.partition("\n")
        level = heading_level(first) if not rest else None
        if level:
            elements.append(Element("heading", first, level=level, confidence=0.8, parser=parser))
            if rest.strip():
                elements.append(Element("paragraph", rest.strip(), parser=parser))
            continue
        elements.append(Element("paragraph", content, parser=parser))
    return elements


def parse_csv(text: str) -> list[Element]:
    rows = [row for row in csv.reader(io.StringIO(text)) if any(cell.strip() for cell in row)]
    width = max((len(row) for row in rows), default=0)
    if len(rows) < 2 or width < 2:
        return parse_plain(text, "csv")
    normalized = [[cell.strip() for cell in row] for row in rows]
    content = table_to_retrieval_text(normalized, table_name="CSV")
    if not content:
        return []
    return [
        Element(
            "table",
            content,
            parser="csv",
            confidence=0.9,
            table_data=normalized,
            metadata={"row_count": len(normalized), "column_count": width},
        )
    ]
