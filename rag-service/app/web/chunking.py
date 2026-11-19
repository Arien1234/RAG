import re

from app.structure.elements import section_label
from app.text_processing import chunk_text, tokens
from app.web.extract import WebPage

SENTENCE = re.compile(r"(?<=[。！？!?])")


def build_web_chunks(page: WebPage, size: int, overlap: int) -> list[dict]:
    pieces: list[dict] = []
    for path, blocks in _groups(page.elements):
        kind = _kind(blocks)
        units = [block.text.strip() for block in blocks if block.text.strip()]
        if not units:
            continue
        packed = _pack(units, size, overlap)
        label = section_label(path)
        related = [link for link in page.links if link.get("section") == label][:8]
        for body in packed:
            if not body.strip():
                continue
            pieces.append(
                {
                    "content": f"{label}\n{body}" if label else body,
                    "body": body,
                    "page_number": None,
                    "section": label,
                    "kind": kind,
                    "heading_path": list(path),
                    "links": related,
                    "url": page.url,
                    "canonical_url": page.canonical_url,
                    "content_hash": page.content_hash,
                }
            )
    return pieces


def _groups(elements):
    content = [element for element in elements if element.type != "heading" and element.text.strip()]
    has_heading = any(element.type == "heading" for element in elements)
    if has_heading or len([element for element in content if element.type == "paragraph"]) < 3:
        return _by_section(content)
    return _by_topic(content)


def _by_section(elements):
    groups = []
    for element in elements:
        path = list(element.section_path)
        structural = element.type in {"table", "code"}
        if (
            groups
            and groups[-1][0] == path
            and not structural
            and groups[-1][1][-1].type not in {"table", "code"}
        ):
            groups[-1][1].append(element)
        else:
            groups.append((path, [element]))
    return groups


def _by_topic(elements):
    groups = []
    bucket: list = []
    for element in elements:
        if element.type in {"table", "code"}:
            if bucket:
                groups.append(([], bucket))
                bucket = []
            groups.append((list(element.section_path), [element]))
            continue
        if bucket and _overlap(bucket[-1].text, element.text) < 0.12:
            groups.append(([], bucket))
            bucket = [element]
        else:
            bucket.append(element)
    if bucket:
        groups.append(([], bucket))
    return groups


def _overlap(left: str, right: str) -> float:
    first, second = tokens(left), tokens(right)
    if not first or not second:
        return 0.0
    return len(first & second) / min(len(first), len(second))


def _kind(blocks) -> str:
    kinds = {block.type for block in blocks}
    if kinds == {"list"}:
        return "list"
    if kinds == {"table"}:
        return "table"
    if kinds == {"code"}:
        return "code"
    return "paragraph"


def _pack(units: list[str], size: int, overlap: int) -> list[str]:
    chunks: list[str] = []
    buffer: list[str] = []
    length = 0
    for unit in units:
        if len(unit) > size:
            if buffer:
                chunks.append("\n\n".join(buffer))
                buffer = []
                length = 0
            chunks.extend(_split_long(unit, size, overlap))
            continue
        extra = len(unit) + (2 if buffer else 0)
        if buffer and length + extra > size:
            chunks.append("\n\n".join(buffer))
            buffer = [unit]
            length = len(unit)
        else:
            buffer.append(unit)
            length += extra
    if buffer:
        chunks.append("\n\n".join(buffer))
    return chunks


def _split_long(text: str, size: int, overlap: int) -> list[str]:
    parts = [part.strip() for part in SENTENCE.split(text) if part.strip()]
    if len(parts) <= 1:
        return chunk_text(text, size, overlap)
    chunks: list[str] = []
    buffer: list[str] = []
    length = 0
    for part in parts:
        if len(part) > size:
            if buffer:
                chunks.append("".join(buffer))
                buffer = []
                length = 0
            chunks.extend(chunk_text(part, size, overlap))
            continue
        if buffer and length + len(part) > size:
            chunks.append("".join(buffer))
            buffer = [part]
            length = len(part)
        else:
            buffer.append(part)
            length += len(part)
    if buffer:
        chunks.append("".join(buffer))
    return chunks
