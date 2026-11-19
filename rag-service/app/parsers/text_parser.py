import csv
import io

from app.structure.elements import Element
from app.structure.heading import heading_level
from app.text_processing import normalize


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
    header = [cell.strip() or f"列{index}" for index, cell in enumerate(rows[0], start=1)]
    lines = []
    for row in rows[1:]:
        pairs = [f"{header[index]}: {cell.strip()}" for index, cell in enumerate(row) if index < len(header) and cell.strip()]
        if pairs:
            lines.append(" | ".join(pairs))
    content = "\n".join(lines)
    return [Element("table", content, parser="csv", confidence=0.9)] if content else []
