from app.structure.elements import Element
from app.web.extract import elements_from_html, page_from_html
from app.web.fetch import fetch_html


def parse_html(raw: str, url: str | None = None) -> list[Element]:
    elements = elements_from_html(raw, url)
    if not any(element.text.strip() for element in elements):
        raise ValueError("没有提取到网页正文")
    return elements


def parse_url(url: str) -> list[Element]:
    downloaded, final_url = fetch_html(url)
    return page_from_html(downloaded, final_url).elements
