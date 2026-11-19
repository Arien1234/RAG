import hashlib
import re
from dataclasses import dataclass, field
from datetime import datetime
from urllib.parse import urljoin

import trafilatura
from lxml import html as lxml_html
from lxml.html import HtmlElement

from app.structure.elements import Element, section_label
from app.structure.hierarchy import assign_hierarchy
from app.text_processing import normalize

DROP_TAGS = {"script", "style", "noscript", "svg", "iframe", "canvas", "form", "nav", "footer", "button"}
NOISE = re.compile(
    r"nav|menu|footer|cookie|banner|advert|ads|sidebar|comment|related|share|social|breadcrumb|pagination|popup",
    re.IGNORECASE,
)
BOILERPLATE = {"首页", "登录", "注册", "联系我们", "关于我们", "版权所有", "隐私政策", "回到顶部"}


@dataclass
class WebPage:
    url: str
    canonical_url: str
    title: str
    elements: list[Element]
    links: list[dict] = field(default_factory=list)
    content_hash: str = ""
    crawled_at: str = ""

    def preview(self) -> dict:
        return {
            "url": self.url,
            "canonicalUrl": self.canonical_url,
            "title": self.title,
            "contentHash": self.content_hash,
            "crawledAt": self.crawled_at,
            "links": self.links[:40],
        }


def page_from_html(raw: str, url: str) -> WebPage:
    elements, links, title, canonical = read_document(raw, url)
    body = "".join(element.text for element in elements if element.type != "heading")
    if len(body) < 80:
        raise ValueError("没有提取到可读正文。脚本渲染、登录页或列表页不适合采集，可以把网页另存为 HTML 再上传。")
    return WebPage(
        url=url,
        canonical_url=canonical or url,
        title=title,
        elements=elements,
        links=links[:40],
        content_hash=hashlib.sha256(body.encode("utf-8")).hexdigest(),
        crawled_at=datetime.now().astimezone().isoformat(timespec="seconds"),
    )


def elements_from_html(raw: str, url: str | None = None) -> list[Element]:
    elements, _, _, _ = read_document(raw, url)
    return elements


def read_document(raw: str, url: str | None) -> tuple[list[Element], list[dict], str, str]:
    title, canonical = _metadata(raw, url)
    root = _main_root(raw, url)
    if isinstance(root, HtmlElement):
        _prune(root)
    elements: list[Element] = []
    pending: list[tuple[int, dict]] = []
    stack: list[tuple[int, str]] = []
    _walk(root, elements, pending, stack, url)
    if title and not any(element.type == "heading" and element.level == 1 for element in elements):
        elements.insert(0, Element("heading", title, level=1, parser="web", confidence=0.8))
        pending = [(index + 1, link) for index, link in pending]
    assign_hierarchy(elements)
    links: list[dict] = []
    seen: set[tuple[str, str | None]] = set()
    for index, link in pending:
        link["section"] = section_label(elements[index].section_path)
        key = (link["href"], link["section"])
        if key in seen:
            continue
        seen.add(key)
        links.append(link)
    return elements, links, title, canonical or (url or "")


def _metadata(raw: str, url: str | None) -> tuple[str, str]:
    try:
        document = lxml_html.fromstring(raw)
    except Exception:
        return "", url or ""
    title = ""
    heading = document.find(".//h1")
    if heading is not None and normalize(heading.text_content()):
        title = normalize(heading.text_content())
    else:
        title_node = document.find(".//title")
        if title_node is not None:
            title = normalize(title_node.text_content())
    canonical = url or ""
    for link in document.xpath("//link[@href]"):
        rel = link.get("rel")
        rel_text = " ".join(rel) if isinstance(rel, list) else str(rel or "")
        if "canonical" in rel_text.lower():
            canonical = urljoin(url or "", link.get("href"))
            break
    return title[:200], canonical


def _main_root(raw: str, url: str | None):
    structured = _structured_root(raw)
    if structured is not None:
        return structured
    cleaned = trafilatura.extract(
        raw,
        url=url,
        output_format="html",
        include_comments=False,
        include_tables=True,
        include_formatting=True,
        include_links=True,
    )
    if cleaned:
        try:
            cleaned_root = lxml_html.fromstring(cleaned)
            if len(normalize(cleaned_root.text_content())) >= 80:
                return cleaned_root
        except Exception:
            pass
    document = lxml_html.fromstring(raw)
    candidates = document.xpath("//article|//main|//*[@role='main']")
    if candidates:
        return max(candidates, key=lambda node: len(node.text_content() or ""))
    return document.find("body") if document.find("body") is not None else document


def _structured_root(raw: str):
    try:
        document = lxml_html.fromstring(raw)
    except Exception:
        return None
    for node in list(document.xpath("//script|//style|//noscript|//nav|//footer")):
        if node.getparent() is not None:
            node.drop_tree()
    headings = [node for node in document.xpath("//h1|//h2|//h3|//h4|//h5|//h6") if normalize(node.text_content())]
    if not headings:
        return None
    best = None
    best_key: tuple[int, int] | None = None
    seen: set[int] = set()
    for heading in headings:
        node = heading
        while node is not None and node.tag not in {"html", "body"}:
            marker = id(node)
            if marker not in seen:
                seen.add(marker)
                text_len = len(normalize(node.text_content() or ""))
                heads = _heading_count(node)
                paragraphs = len(node.xpath(".//p"))
                if text_len >= 80 and (heads >= 2 or (heads >= 1 and paragraphs >= 2)):
                    key = (heads, -text_len)
                    if best_key is None or key > best_key:
                        best = node
                        best_key = key
            node = node.getparent()
    return best


def _heading_count(node) -> int:
    count = len(node.xpath(".//h1|.//h2|.//h3|.//h4|.//h5|.//h6"))
    if isinstance(node.tag, str) and node.tag in {f"h{level}" for level in range(1, 7)}:
        count += 1
    return count


def _prune(root: HtmlElement) -> None:
    for node in list(root.xpath(".//*")):
        if not isinstance(node.tag, str):
            continue
        if node.getparent() is None:
            continue
        if node.tag in DROP_TAGS:
            node.drop_tree()
            continue
        if node.tag in {"article", "main"}:
            continue
        marker = " ".join(node.get("class") or []) + " " + (node.get("id") or "")
        if NOISE.search(marker):
            node.drop_tree()
            continue
        if node.tag in {"header", "aside"} and _link_heavy(node):
            node.drop_tree()


def _link_heavy(node: HtmlElement) -> bool:
    text = normalize(node.text_content() or "")
    if len(text) > 400:
        return False
    linked = normalize("".join(anchor.text_content() or "" for anchor in node.xpath(".//a")))
    if not text:
        return True
    return len(linked) / len(text) > 0.6


def _walk(node, elements: list[Element], links: list[tuple[int, dict]], stack: list[tuple[int, str]], base: str | None) -> None:
    if not isinstance(getattr(node, "tag", None), str):
        return
    tag = node.tag
    if tag in {f"h{level}" for level in range(1, 7)}:
        text = normalize(node.text_content())
        if text:
            level = int(tag[1])
            while stack and stack[-1][0] >= level:
                stack.pop()
            stack.append((level, text[:200]))
            elements.append(Element("heading", text[:200], level=level, parser="web", confidence=0.95))
        return
    if tag in {"ul", "ol"}:
        _add_text(elements, links, base, node, "list", _list_text(node))
        return
    if tag == "table":
        _add_text(elements, links, base, node, "table", _table_text(node))
        return
    if tag == "pre":
        text = node.text_content().strip()
        if text:
            _add_text(elements, links, base, node, "code", text[:4000])
        return
    if tag in {"p", "blockquote"}:
        _add_text(elements, links, base, node, "paragraph", normalize(node.text_content()))
        return
    if tag == "img":
        alt = normalize(node.get("alt") or "")
        if alt:
            elements.append(Element("paragraph", f"图片：{alt}"[:300], parser="web"))
        return
    for child in node:
        _walk(child, elements, links, stack, base)


def _add_text(elements, links, base, node, kind: str, text: str) -> None:
    cleaned = text.strip()
    if not cleaned or cleaned in BOILERPLATE:
        return
    elements.append(Element(kind, cleaned[:4000], parser="web"))
    index = len(elements) - 1
    for anchor in node.xpath(".//a[@href]"):
        href = anchor.get("href") or ""
        if href.startswith(("#", "javascript:", "mailto:")):
            continue
        label = normalize(anchor.text_content())[:120]
        if not label:
            continue
        links.append((index, {"text": label, "href": urljoin(base or "", href)}))


def _list_text(node) -> str:
    rows = []
    for index, item in enumerate(node.xpath("./li"), start=1):
        text = normalize(item.text_content())
        if not text or text in BOILERPLATE:
            continue
        prefix = f"{index}." if node.tag == "ol" else "-"
        rows.append(f"{prefix} {text}")
    return "\n".join(rows)


def _table_text(node) -> str:
    rows = []
    for row in node.xpath(".//tr"):
        cells = [normalize(cell.text_content()) for cell in row.xpath("./th|./td")]
        cells = [cell for cell in cells if cell]
        if cells:
            rows.append(" | ".join(cells))
    return "\n".join(rows)
