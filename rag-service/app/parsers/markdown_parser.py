import re

from app.structure.elements import Element
from app.text_processing import normalize

FENCE = re.compile(r"^(?P<mark>`{3,}|~{3,})")
HEADING = re.compile(r"^(#{1,6})\s+(\S.*?)\s*$")
LIST_ITEM = re.compile(r"^\s*(?:[-*+]|\d+[.)])\s+\S")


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
        content = normalize("\n".join(row for row in rows if row.strip(" |-")))
        if content:
            elements.append(Element("table", content, parser=parser))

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
            elements.append(Element("heading", heading.group(2).strip(), level=len(heading.group(1)), confidence=1, parser=parser))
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
