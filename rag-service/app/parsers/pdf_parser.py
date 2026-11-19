from dataclasses import dataclass

from pypdf import PdfReader

from app.structure.elements import Element
from app.structure.heading import font_level, heading_level
from app.text_processing import normalize


@dataclass
class Span:
    text: str
    size: float
    bold: bool
    x: float
    y: float


@dataclass
class Line:
    text: str
    size: float
    bold: bool


def parse_pdf(path) -> list[Element]:
    reader = PdfReader(str(path))
    elements: list[Element] = []
    for index, page in enumerate(reader.pages, start=1):
        lines = _lines(page)
        if not lines:
            fallback = normalize(page.extract_text() or "")
            if fallback:
                elements.extend(_plain_page(fallback, index))
            continue
        body = _body_size(lines)
        paragraph: list[str] = []

        def flush() -> None:
            content = normalize("\n".join(paragraph))
            paragraph.clear()
            if content:
                elements.append(Element("paragraph", content, page=index, parser="pdf", confidence=0.8))

        for line in lines:
            level = _line_level(line, body)
            if level:
                flush()
                elements.append(Element("heading", line.text, level=level, page=index, confidence=0.86 if heading_level(line.text) else 0.62, parser="pdf"))
                continue
            paragraph.append(line.text)
        flush()
    return elements


def _lines(page) -> list[Line]:
    spans: list[Span] = []

    def visit(text, _cm, tm, font_dict, font_size) -> None:
        content = text.replace("\x00", "").strip()
        if not content:
            return
        font_name = ""
        if isinstance(font_dict, dict):
            font_name = str(font_dict.get("/BaseFont") or "")
        spans.append(Span(content, float(font_size or 0), "bold" in font_name.lower(), float(tm[4]), float(tm[5])))

    try:
        page.extract_text(visitor_text=visit)
    except Exception:
        return []
    if not spans:
        return []
    spans.sort(key=lambda item: (-round(item.y, 1), item.x))
    grouped: list[list[Span]] = []
    for span in spans:
        if grouped and abs(grouped[-1][0].y - span.y) <= 2.5:
            grouped[-1].append(span)
        else:
            grouped.append([span])
    lines: list[Line] = []
    for group in grouped:
        ordered = sorted(group, key=lambda item: item.x)
        text = normalize("".join(item.text for item in ordered))
        if not text:
            continue
        size = max(item.size for item in ordered)
        lines.append(Line(text, size, any(item.bold for item in ordered)))
    return lines


def _body_size(lines: list[Line]) -> float:
    samples = sorted(line.size for line in lines if len(line.text) >= 12 and line.size > 0)
    if not samples:
        samples = sorted(line.size for line in lines if line.size > 0)
    if not samples:
        return 0
    return samples[len(samples) // 2]


def _line_level(line: Line, body: float) -> int | None:
    numbered = heading_level(line.text)
    if numbered and len(line.text) <= 80:
        return numbered
    if len(line.text) > 48 or line.text.endswith(("。", "；", ";", "，")):
        return None
    prominent = body > 0 and line.size >= body * 1.18
    if (prominent or line.bold) and len(line.text) <= 40:
        return font_level(line.size, body)
    return None


def _plain_page(text: str, page: int) -> list[Element]:
    elements: list[Element] = []
    for block in text.split("\n\n"):
        content = block.strip()
        if not content:
            continue
        first, _, rest = content.partition("\n")
        level = heading_level(first)
        if level and len(first) <= 80:
            elements.append(Element("heading", first, level=level, page=page, confidence=0.55, parser="pdf"))
            if rest.strip():
                elements.append(Element("paragraph", rest.strip(), page=page, parser="pdf", confidence=0.55))
            continue
        elements.append(Element("paragraph", content, page=page, parser="pdf", confidence=0.55))
    return elements
