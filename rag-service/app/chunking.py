from app.structure.elements import Element, section_label
from app.text_processing import chunk_text, normalize

MERGEABLE = {"paragraph", "list"}


def build_chunks(elements: list[Element], size: int, overlap: int) -> list[dict]:
    chunks: list[dict] = []
    group: list[Element] = []

    def flush() -> None:
        if not group:
            return
        kind = group[0].type if len({item.type for item in group}) == 1 else "paragraph"
        text = normalize("\n\n".join(item.text for item in group if item.text.strip()))
        path = section_label(group[0].section_path)
        page = next((item.page for item in group if item.page), None)
        group.clear()
        if not text:
            return
        for piece in chunk_text(text, size, overlap):
            chunks.append(
                {
                    "content": f"{path}\n{piece}" if path else piece,
                    "body": piece,
                    "page_number": page,
                    "section": path,
                    "kind": kind,
                }
            )

    for element in elements:
        if element.type == "heading" or not element.text.strip():
            continue
        if element.type not in MERGEABLE:
            flush()
            group.append(element)
            flush()
            continue
        same_section = group and group[0].section_path == element.section_path
        same_page = group and group[0].page == element.page
        if group and not (same_section and same_page):
            flush()
        group.append(element)
    flush()
    return chunks
