from __future__ import annotations

import re
from pathlib import Path

from app.parsers.base import BaseParser, ParseError
from app.structure.elements import Document, Element
from app.structure.hierarchy import assign_hierarchy
from app.structure.table_text import table_to_retrieval_text
from app.text_processing import normalize

FENCE = re.compile(r"^(?P<mark>`{3,}|~{3,})")
HEADING = re.compile(r"^(#{1,6})\s+(\S.*?)\s*$")
LIST_ITEM = re.compile(r"^\s*(?:[-*+]|\d+[.)])\s+\S")


class MarkdownParser(BaseParser):
    name = "markdown"
    extensions = (".md", ".markdown")

    def parse(self, path: Path, *, document_id: str = "", source: str = "") -> Document:
        text = path.read_text(encoding="utf-8", errors="replace")
        elements = parse_markdown(text, parser=self.name)
        if not elements:
            raise ParseError("Markdown 文件为空或无法解析", parser=self.name)
        document = Document(
            document_id=document_id or path.stem,
            filename=path.name,
            file_type="markdown",
            source=source or str(path),
            elements=assign_hierarchy(elements),
            metadata={"parser": self.name},
        )
        document.ensure_title()
        return document


def _rule(line: str) -> bool:
    stripped = line.strip()
    return "-" in stripped and bool(re.fullmatch(r"[\s|:\-]+", stripped))


def parse_markdown(text: str, parser: str = "markdown") -> list[Element]:
    elements: list[Element] = []
    paragraph: list[str] = []
    items: list[str] = []
    table: list[str] = []
    code: list[str] = []
    in_code = False
    fence = ""

    def flush_paragraph() -> None:
        content = normalize("\n".join(paragraph))
        paragraph.clear()
        if content:
            elements.append(Element("paragraph", content, parser=parser))

    def flush_list() -> None:
        content = normalize("\n".join(items))
        items.clear()
        if content:
            elements.append(Element("list", content, parser=parser))

    def flush_table() -> None:
        rows = [line.strip().strip("|") for line in table if not _rule(line)]
        table.clear()
        matrix: list[list[str]] = []
        for row in rows:
            if not row.strip(" |-"):
                continue
            matrix.append([cell.strip() for cell in row.split("|")])
        content = table_to_retrieval_text(matrix) if matrix else ""
        if content:
            elements.append(
                Element(
                    "table",
                    content,
                    parser=parser,
                    table_data=matrix,
                    metadata={"row_count": len(matrix)},
                )
            )

    for raw in text.splitlines():
        line = raw.rstrip()
        if in_code:
            if line.strip().startswith(fence):
                elements.append(Element("code", "\n".join(code).strip("\n"), parser=parser))
                code.clear()
                in_code = False
            else:
                code.append(raw)
            continue
        opening = FENCE.match(line.strip())
        if opening:
            flush_paragraph()
            flush_list()
            flush_table()
            fence = opening.group("mark")[0] * 3
            in_code = True
            continue
        if line.strip().startswith("|") and line.count("|") >= 2:
            flush_paragraph()
            flush_list()
            table.append(line)
            continue
        if table:
            flush_table()
        heading = HEADING.match(line)
        if heading:
            flush_paragraph()
            flush_list()
            elements.append(
                Element(
                    "heading",
                    heading.group(2).strip(),
                    level=len(heading.group(1)),
                    confidence=1,
                    parser=parser,
                )
            )
            continue
        if LIST_ITEM.match(line):
            flush_paragraph()
            items.append(line.strip())
            continue
        if not line.strip():
            flush_paragraph()
            flush_list()
            continue
        flush_list()
        paragraph.append(line.strip())
    if in_code and code:
        elements.append(Element("code", "\n".join(code).strip("\n"), parser=parser))
    flush_paragraph()
    flush_list()
    flush_table()
    return elements
