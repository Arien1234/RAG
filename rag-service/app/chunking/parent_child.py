from __future__ import annotations

from collections import defaultdict

from app.chunking.models import ChunkRecord
from app.chunking.tokens import count_tokens, trim_to_tokens
from app.structure.elements import Element, section_label


def attach_parents(
    children: list[ChunkRecord],
    elements: list[Element],
    *,
    parent_max_tokens: int,
) -> tuple[list[ChunkRecord], list[ChunkRecord]]:
    """Build parent section chunks and link children via parent_id.

    Parents are not indexable by default (retrieval uses children).
    """
    section_bodies: dict[tuple[str, ...], list[str]] = defaultdict(list)
    section_pages: dict[tuple[str, ...], int | None] = {}
    section_element_ids: dict[tuple[str, ...], list[str]] = defaultdict(list)

    for element in elements:
        if element.type == "heading" or not element.text.strip():
            continue
        key = tuple(element.section_path)
        section_bodies[key].append(element.text.strip())
        section_element_ids[key].extend([element.element_id] if element.element_id else [])
        if key not in section_pages:
            section_pages[key] = element.page

    parents: list[ChunkRecord] = []
    parent_by_key: dict[tuple[str, ...], ChunkRecord] = {}
    for key, parts in section_bodies.items():
        body = "\n\n".join(parts).strip()
        if not body:
            continue
        if count_tokens(body) > parent_max_tokens:
            body = trim_to_tokens(body, parent_max_tokens)
        path = section_label(list(key))
        parent = ChunkRecord(
            body=body,
            kind="section",
            section=path,
            page_number=section_pages.get(key),
            role="parent",
            heading_path=list(key),
            element_ids=section_element_ids.get(key, []),
            indexable=False,
            metadata={"strategy": "parent_section"},
        )
        parents.append(parent)
        parent_by_key[key] = parent

    linked: list[ChunkRecord] = []
    for child in children:
        key = tuple(child.heading_path)
        parent = parent_by_key.get(key)
        if parent is None and child.section:
            # Fallback: match by label.
            for candidate_key, candidate in parent_by_key.items():
                if section_label(list(candidate_key)) == child.section:
                    parent = candidate
                    break
        if parent is not None:
            # If child nearly equals parent, keep a single indexable child without duplication.
            if _almost_same(child.body, parent.body):
                child.parent_id = None
                child.role = "child"
                child.indexable = True
                child.metadata["standalone"] = True
            else:
                child.parent_id = parent.chunk_id
                child.role = "child"
                child.indexable = True
        else:
            child.role = "child"
            child.indexable = True
        linked.append(child)

    # Drop parents that have no children referencing them.
    used = {item.parent_id for item in linked if item.parent_id}
    parents = [item for item in parents if item.chunk_id in used]
    return parents, linked


def _almost_same(left: str, right: str) -> bool:
    a = left.strip()
    b = right.strip()
    if a == b:
        return True
    if not a or not b:
        return False
    shorter, longer = (a, b) if len(a) <= len(b) else (b, a)
    return shorter in longer and count_tokens(longer) - count_tokens(shorter) <= 40
