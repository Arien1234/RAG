import re

from pptx import Presentation
from pptx.enum.shapes import PP_PLACEHOLDER

from app.structure.elements import Element
from app.text_processing import normalize

TITLE_TYPES = {PP_PLACEHOLDER.TITLE, PP_PLACEHOLDER.CENTER_TITLE}
STEP = re.compile(r"^(?:步骤\s*\d+|第\s*[0-9一二三四五六七八九十]+\s*步)\s*[:：].+")


def parse_pptx(path) -> list[Element]:
    presentation = Presentation(str(path))
    elements: list[Element] = []
    section_title = ""
    current_step = ""
    previous_body = ""
    for index, slide in enumerate(presentation.slides, start=1):
        title = _title(slide)
        lines = _lines(slide, title)
        step, body_lines = _split_step(lines)
        body = normalize("\n".join(body_lines))
        repeated = bool(body and body == previous_body)
        if repeated:
            body = ""
        elif body:
            previous_body = body
        if title and title != section_title:
            elements.append(Element("heading", title, level=1, page=index, confidence=0.95, parser="pptx"))
            section_title = title
            current_step = ""
        if step and step != current_step:
            elements.append(Element("heading", step, level=2, page=index, confidence=0.86, parser="pptx"))
            current_step = step
        notes = _notes(slide)
        if body:
            elements.append(Element("paragraph", body, page=index, parser="pptx"))
        elif repeated or not step:
            elements.append(Element("paragraph", "本页是操作截图。", page=index, parser="pptx", confidence=0.55))
        if notes and notes != body:
            elements.append(Element("paragraph", f"备注：{notes}", page=index, parser="pptx", confidence=0.9))
    return elements


def _title(slide) -> str:
    for shape in slide.shapes:
        if not getattr(shape, "has_text_frame", False):
            continue
        if getattr(shape, "is_placeholder", False) and shape.placeholder_format.type in TITLE_TYPES:
            return normalize(shape.text)
    return ""


def _lines(slide, title: str) -> list[str]:
    shapes = sorted(slide.shapes, key=lambda shape: (int(getattr(shape, "top", 0) or 0), int(getattr(shape, "left", 0) or 0)))
    lines: list[str] = []
    for shape in shapes:
        if not getattr(shape, "has_text_frame", False):
            continue
        if getattr(shape, "is_placeholder", False) and shape.placeholder_format.type in TITLE_TYPES:
            continue
        for paragraph in shape.text_frame.paragraphs:
            text = normalize(paragraph.text)
            if not text or text == title or (lines and lines[-1] == text):
                continue
            lines.append(text)
    return lines


def _split_step(lines: list[str]) -> tuple[str, list[str]]:
    if lines and STEP.match(lines[0]):
        return lines[0][:80], lines[1:]
    return "", lines


def _notes(slide) -> str:
    if not slide.has_notes_slide:
        return ""
    frame = slide.notes_slide.notes_text_frame
    return normalize(frame.text or "") if frame is not None else ""
