from app.structure.elements import Document, Element


def test_element_aliases_and_serialization():
    element = Element("paragraph", "hello", page=2, table_data=[["a", "b"]])
    assert element.element_type == "paragraph"
    assert element.content == "hello"
    assert element.page_number == 2
    payload = element.to_dict()
    assert payload["content"] == "hello"
    assert payload["page_number"] == 2


def test_document_ensure_title_from_heading():
    document = Document(
        document_id="d1",
        filename="a.md",
        file_type="markdown",
        elements=[Element("heading", "标题A", level=1), Element("paragraph", "正文")],
    )
    document.ensure_title()
    assert document.title == "标题A"
