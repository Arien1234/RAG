from app.structure.elements import Element


def assign_hierarchy(elements: list[Element]) -> list[Element]:
    stack: list[Element] = []
    for index, element in enumerate(elements, start=1):
        element.element_id = f"e{index}"
        element.order = index
        if element.type == "heading" and element.level > 0:
            while stack and stack[-1].level >= element.level:
                stack.pop()
            parent = stack[-1] if stack else None
            element.parent_id = parent.element_id if parent else None
            element.section_path = [*(parent.section_path if parent else []), element.text]
            stack.append(element)
            continue
        parent = stack[-1] if stack else None
        element.parent_id = parent.element_id if parent else None
        element.section_path = list(parent.section_path) if parent else []
    return elements


def outline(elements: list[Element]) -> list[dict]:
    nodes: list[dict] = []
    index: dict[str, dict] = {}
    for element in elements:
        if element.type != "heading":
            continue
        node = {"text": element.text, "level": element.level, "page": element.page, "children": []}
        index[element.element_id] = node
        parent = index.get(element.parent_id or "")
        if parent is None:
            nodes.append(node)
        else:
            parent["children"].append(node)
    return nodes


def structure_counts(elements: list[Element]) -> dict[str, int]:
    pages = {element.page for element in elements if element.page}
    counts = {
        "heading": 0,
        "paragraph": 0,
        "list": 0,
        "table": 0,
        "code": 0,
        "image": 0,
        "caption": 0,
        "formula": 0,
        "hyperlink": 0,
        "page": len(pages),
    }
    for element in elements:
        if element.type in counts:
            counts[element.type] += 1
    return counts
