from __future__ import annotations

from dataclasses import dataclass
from pathlib import Path

from app.parsers.base import BaseParser, ParseError
from app.structure.elements import Document, Element
from app.structure.heading import font_level, heading_level
from app.structure.hierarchy import assign_hierarchy
from app.structure.table_text import table_to_retrieval_text
from app.text_processing import normalize


@dataclass
class _Line:
    text: str
    size: float
    bold: bool
    y0: float


class PdfParser(BaseParser):
    name = "pdf"
    extensions = (".pdf",)

    def parse(self, path: Path, *, document_id: str = "", source: str = "") -> Document:
        warnings: list[str] = []
        elements: list[Element] = []
        engine = "pymupdf"

        try:
            elements, warnings = _parse_with_pymupdf(path)
        except Exception as pymupdf_error:
            warnings.append(f"PyMuPDF 解析失败，回退 pypdf：{pymupdf_error}")
            engine = "pypdf"
            try:
                elements = _parse_with_pypdf(path)
            except Exception as pypdf_error:
                raise ParseError(
                    f"PDF 解析失败（PyMuPDF: {pymupdf_error}; pypdf: {pypdf_error})",
                    parser=self.name,
                    cause=pypdf_error,
                ) from pypdf_error

        has_text = any(item.text.strip() for item in elements)
        if not has_text:
            # Allow image-only PDFs through; load_document may caption images via Qwen-VL.
            warnings.append("PDF 未提取到文字，将尝试图片理解（若已开启 VISION_CAPTION_ENABLED）")
            elements.append(
                Element(
                    "paragraph",
                    "（本文件主要为图片/扫描页，文字待视觉模型转写）",
                    page=1,
                    parser=self.name,
                    confidence=0.2,
                    metadata={"awaiting_vision": True},
                )
            )

        document = Document(
            document_id=document_id or path.stem,
            filename=path.name,
            file_type="pdf",
            source=source or str(path),
            elements=assign_hierarchy(elements),
            warnings=warnings,
            metadata={"parser": self.name, "engine": engine},
        )
        document.ensure_title()
        return document


def parse_pdf(path) -> list[Element]:
    return PdfParser().parse(Path(path)).elements


def _parse_with_pymupdf(path: Path) -> tuple[list[Element], list[str]]:
    import pymupdf

    warnings: list[str] = []
    elements: list[Element] = []
    scanned_pages: list[int] = []

    with pymupdf.open(str(path)) as doc:
        for page_index, page in enumerate(doc, start=1):
            page_elements, page_warnings, likely_scanned = _page_pymupdf(page, page_index)
            elements.extend(page_elements)
            warnings.extend(page_warnings)
            if likely_scanned:
                scanned_pages.append(page_index)

    if scanned_pages and not any(item.text.strip() for item in elements):
        raise ParseError(
            f"疑似扫描 PDF（页 {', '.join(map(str, scanned_pages[:8]))}），当前未启用 OCR",
            parser="pdf",
        )
    if scanned_pages:
        warnings.append(
            f"以下页面文字很少，可能是扫描页：{', '.join(map(str, scanned_pages[:12]))}（未启用 OCR）"
        )
    return elements, warnings


def _page_pymupdf(page, page_index: int) -> tuple[list[Element], list[str], bool]:
    warnings: list[str] = []
    elements: list[Element] = []

    table_rects = []
    try:
        found = page.find_tables()
        tables = list(getattr(found, "tables", []) or found)
    except Exception as error:
        tables = []
        warnings.append(f"第 {page_index} 页表格检测失败：{error}")

    for table in tables:
        try:
            raw_rows = table.extract()
        except Exception:
            continue
        rows = [[normalize(cell or "") for cell in row] for row in (raw_rows or [])]
        text = table_to_retrieval_text(rows, table_name=f"第{page_index}页表格")
        if not text:
            continue
        elements.append(
            Element(
                "table",
                text,
                page=page_index,
                parser="pdf-pymupdf",
                confidence=0.88,
                table_data=rows,
                metadata={"page": page_index, "bbox": list(getattr(table, "bbox", []) or [])},
            )
        )
        bbox = getattr(table, "bbox", None)
        if bbox is not None:
            table_rects.append(bbox)

    lines = _pymupdf_lines(page, table_rects)
    plain_chars = sum(len(line.text) for line in lines)
    image_count = _image_count(page)
    likely_scanned = plain_chars < 40 and image_count > 0

    if not lines:
        fallback = normalize(page.get_text("text", sort=True) or "")
        if fallback:
            elements.extend(_plain_page(fallback, page_index, parser="pdf-pymupdf"))
        return elements, warnings, likely_scanned

    body = _body_size(lines)
    paragraph: list[str] = []

    def flush() -> None:
        content = normalize("\n".join(paragraph))
        paragraph.clear()
        if content:
            elements.append(
                Element("paragraph", content, page=page_index, parser="pdf-pymupdf", confidence=0.85)
            )

    for line in lines:
        level = _line_level(line, body)
        if level:
            flush()
            elements.append(
                Element(
                    "heading",
                    line.text,
                    level=level,
                    page=page_index,
                    confidence=0.86 if heading_level(line.text) else 0.62,
                    parser="pdf-pymupdf",
                )
            )
            continue
        paragraph.append(line.text)
    flush()
    return elements, warnings, likely_scanned


def _pymupdf_lines(page, table_rects: list) -> list[_Line]:
    data = page.get_text("dict", sort=True)
    lines: list[_Line] = []
    for block in data.get("blocks") or []:
        if block.get("type") != 0:
            continue
        bbox = block.get("bbox")
        if bbox and _overlaps_any(bbox, table_rects):
            continue
        for line in block.get("lines") or []:
            spans = line.get("spans") or []
            if not spans:
                continue
            text = normalize("".join(str(span.get("text") or "") for span in spans))
            if not text:
                continue
            size = max(float(span.get("size") or 0) for span in spans)
            bold = any("bold" in str(span.get("font") or "").lower() or int(span.get("flags") or 0) & 2**4 for span in spans)
            y0 = float((line.get("bbox") or [0, 0, 0, 0])[1])
            lines.append(_Line(text=text, size=size, bold=bold, y0=y0))
    return lines


def _overlaps_any(bbox, table_rects: list) -> bool:
    if not table_rects:
        return False
    x0, y0, x1, y1 = bbox
    for rect in table_rects:
        tx0, ty0, tx1, ty1 = rect
        if x0 < tx1 and x1 > tx0 and y0 < ty1 and y1 > ty0:
            # Treat as overlapping when most of the block sits inside the table.
            overlap_h = min(x1, tx1) - max(x0, tx0)
            overlap_v = min(y1, ty1) - max(y0, ty0)
            if overlap_h > 0 and overlap_v > 0:
                block_area = max((x1 - x0) * (y1 - y0), 1.0)
                if (overlap_h * overlap_v) / block_area >= 0.5:
                    return True
    return False


def _image_count(page) -> int:
    try:
        return len(page.get_images(full=True) or [])
    except Exception:
        return 0


def _parse_with_pypdf(path: Path) -> list[Element]:
    from pypdf import PdfReader

    reader = PdfReader(str(path))
    elements: list[Element] = []
    for index, page in enumerate(reader.pages, start=1):
        text = normalize(page.extract_text() or "")
        if text:
            elements.extend(_plain_page(text, index, parser="pdf-pypdf"))
    return elements


def _body_size(lines: list[_Line]) -> float:
    samples = sorted(line.size for line in lines if len(line.text) >= 12 and line.size > 0)
    if not samples:
        samples = sorted(line.size for line in lines if line.size > 0)
    if not samples:
        return 0
    return samples[len(samples) // 2]


def _line_level(line: _Line, body: float) -> int | None:
    numbered = heading_level(line.text)
    if numbered and len(line.text) <= 80:
        return numbered
    if len(line.text) > 48 or line.text.endswith(("。", "；", ";", "，")):
        return None
    prominent = body > 0 and line.size >= body * 1.18
    if (prominent or line.bold) and len(line.text) <= 40:
        return font_level(line.size, body)
    return None


def _plain_page(text: str, page: int, *, parser: str) -> list[Element]:
    elements: list[Element] = []
    for block in text.split("\n\n"):
        content = block.strip()
        if not content:
            continue
        first, _, rest = content.partition("\n")
        level = heading_level(first)
        if level and len(first) <= 80:
            elements.append(Element("heading", first, level=level, page=page, confidence=0.55, parser=parser))
            if rest.strip():
                elements.append(Element("paragraph", rest.strip(), page=page, parser=parser, confidence=0.55))
            continue
        elements.append(Element("paragraph", content, page=page, parser=parser, confidence=0.55))
    return elements
