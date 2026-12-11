from __future__ import annotations

import re
from pathlib import Path

from docx import Document as DocxFile
from docx.oxml.ns import qn
from docx.table import Table
from docx.text.paragraph import Paragraph

from app.parsers.base import BaseParser, ParseError
from app.structure.elements import Document, Element
from app.structure.heading import heading_level, style_level
from app.structure.hierarchy import assign_hierarchy
from app.structure.table_text import table_to_retrieval_text

COMMAND = re.compile(
    r"^(?:\$env:|\$\w+|[A-Za-z_][A-Za-z0-9_]*\s*=|wsl\b|docker\b|pip3?\b|pipreqs\b|git\b|npm\b|pnpm\b|yarn\b|sudo\b|apt\b|curl\b|wget\b|python3?\b|node\b|mysql\b)",
    re.IGNORECASE,
)
CJK = re.compile(r"[\u4e00-\u9fff]")


class WordParser(BaseParser):
    name = "docx"
    extensions = (".docx",)

    def parse(self, path: Path, *, document_id: str = "", source: str = "") -> Document:
        try:
            document = DocxFile(str(path))
        except Exception as error:
            raise ParseError(f"无法打开 Word：{error}", parser=self.name, cause=error) from error

        elements = _parse_docx_document(document)
        if not any(item.text.strip() for item in elements):
            raise ParseError("Word 中没有提取到可用内容", parser=self.name)

        result = Document(
            document_id=document_id or path.stem,
            filename=path.name,
            file_type="docx",
            source=source or str(path),
            elements=assign_hierarchy(elements),
            metadata={"parser": self.name},
        )
        result.ensure_title()
        return result


def parse_docx(path) -> list[Element]:
    return WordParser().parse(Path(path)).elements


def _parse_docx_document(document: DocxFile) -> list[Element]:
    blocks = list(_iter_blocks(document))
    prepared: list[tuple[str, dict | Table | None]] = []
    for block in blocks:
        if isinstance(block, Paragraph):
            prepared.append(("paragraph", _inspect(block)))
        else:
            prepared.append(("table", block))
    infos = [item for kind, item in prepared if kind == "paragraph" and item is not None]
    for index, item in enumerate(infos):
        item["index"] = index
    elements: list[Element] = []
    parent_level = 1
    for kind, item in prepared:
        if kind == "table":
            table = _table(item)
            if table is not None:
                elements.append(table)
            continue
        if item is None:
            continue
        if item["style_level"] is not None:
            parent_level = item["style_level"]
            elements.append(Element("heading", item["text"], level=parent_level, confidence=0.98, parser="docx"))
            continue
        if item["numbered"] is not None and (item["bold"] or len(item["text"]) <= 40):
            elements.append(Element("heading", item["text"], level=item["numbered"], confidence=0.72, parser="docx"))
            continue
        if _step_heading(item, infos):
            elements.append(
                Element("heading", item["text"], level=min(parent_level + 1, 6), confidence=0.7, parser="docx")
            )
            continue
        if "list" in item["style_name"].lower():
            elements.append(Element("list", item["text"], parser="docx"))
            continue
        elements.append(Element("paragraph", item["text"], parser="docx"))
    return elements


def _iter_blocks(document: DocxFile):
    for child in document.element.body.iterchildren():
        if child.tag == qn("w:p"):
            yield Paragraph(child, document)
        elif child.tag == qn("w:tbl"):
            yield Table(child, document)


def _inspect(paragraph: Paragraph) -> dict | None:
    text = paragraph.text.strip()
    if not text:
        return None
    style_name = paragraph.style.name if paragraph.style is not None else ""
    return {
        "text": text,
        "style_name": style_name,
        "style_level": style_level(style_name),
        "numbered": heading_level(text),
        "bold": _bold(paragraph),
        "command": _command(text),
    }


def _step_heading(item: dict, infos: list[dict]) -> bool:
    text = item["text"]
    if item["command"] or item["numbered"] is not None:
        return False
    cjk = len(CJK.findall(text))
    if cjk < 2 or len(text) > 40:
        return False
    if item["bold"]:
        return True
    if cjk < 2 or len(text) > 32:
        return False
    start = item["index"]
    for follower in infos[start + 1 : start + 5]:
        if follower["command"]:
            return True
        if follower["style_level"] is not None or len(follower["text"]) > 32:
            return False
    return False


def _command(text: str) -> bool:
    return bool(COMMAND.match(text.strip()))


def _bold(paragraph: Paragraph) -> bool:
    runs = [run for run in paragraph.runs if run.text.strip()]
    return bool(runs) and all(run.bold for run in runs)


def _table(table: Table) -> Element | None:
    rows: list[list[str]] = []
    for row in table.rows:
        cells = _unique([cell.text.strip() for cell in row.cells])
        if any(cells):
            rows.append(cells)
    text = table_to_retrieval_text(rows)
    if not text:
        return None
    return Element(
        "table",
        text,
        parser="docx",
        confidence=0.95,
        table_data=rows,
        metadata={"row_count": len(rows), "column_count": max((len(row) for row in rows), default=0)},
    )


def _unique(cells: list[str]) -> list[str]:
    values: list[str] = []
    for cell in cells:
        if not values or values[-1] != cell:
            values.append(cell)
    return values
