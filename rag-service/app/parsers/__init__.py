from pathlib import Path

from app.parsers.excel_parser import parse_xlsx
from app.parsers.html_parser import parse_html, parse_url
from app.parsers.markdown_parser import parse_markdown
from app.parsers.pdf_parser import parse_pdf
from app.parsers.ppt_parser import parse_pptx
from app.parsers.text_parser import parse_csv, parse_plain
from app.parsers.word_parser import parse_docx
from app.structure.hierarchy import assign_hierarchy
from app.text_processing import normalize


def read_text(path: Path) -> str:
    from charset_normalizer import from_bytes

    match = from_bytes(path.read_bytes()).best()
    if match is None:
        return path.read_text(encoding="utf-8", errors="replace")
    return str(match)


def recognize_url(url: str):
    return assign_hierarchy(parse_url(url))


def parse_file(path: Path):
    suffix = path.suffix.lower()
    if suffix == ".csv":
        elements = parse_csv(read_text(path))
    elif suffix == ".txt":
        elements = parse_plain(normalize(read_text(path)))
    elif suffix in {".md", ".markdown"}:
        elements = parse_markdown(read_text(path))
    elif suffix == ".pdf":
        elements = parse_pdf(path)
    elif suffix == ".docx":
        elements = parse_docx(path)
    elif suffix == ".xlsx":
        elements = parse_xlsx(path)
    elif suffix == ".pptx":
        elements = parse_pptx(path)
    elif suffix in {".html", ".htm"}:
        elements = parse_html(read_text(path))
    else:
        raise ValueError(f"暂不支持这个文件类型：{suffix}")
    return assign_hierarchy(elements)


__all__ = ["parse_file", "recognize_url", "parse_html"]
