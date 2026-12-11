from __future__ import annotations

import re
from pathlib import Path

from pptx import Presentation
from pptx.enum.shapes import MSO_SHAPE_TYPE, PP_PLACEHOLDER

from app.parsers.base import BaseParser, ParseError
from app.structure.elements import Document, Element
from app.structure.hierarchy import assign_hierarchy
from app.structure.table_text import table_to_retrieval_text
from app.text_processing import normalize

TITLE_TYPES = {PP_PLACEHOLDER.TITLE, PP_PLACEHOLDER.CENTER_TITLE}
STEP = re.compile(r"^(?:步骤\s*\d+|第\s*[0-9一二三四五六七八九十]+\s*步)\s*[:：].+")


class PptParser(BaseParser):
    name = "pptx"
    extensions = (".pptx",)

    def parse(self, path: Path, *, document_id: str = "", source: str = "") -> Document:
        try:
            presentation = Presentation(str(path))
        except Exception as error:
            raise ParseError(f"无法打开 PPT：{error}", parser=self.name, cause=error) from error

        elements: list[Element] = []
        warnings: list[str] = []
        section_title = ""
        current_step = ""
        previous_body = ""
        image_count = 0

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
                elements.append(Element("heading", title, level=1, page=index, confidence=0.95, parser=self.name))
                section_title = title
                current_step = ""
            if step and step != current_step:
                elements.append(Element("heading", step, level=2, page=index, confidence=0.86, parser=self.name))
                current_step = step

            for table_element in _tables(slide, index):
                elements.append(table_element)

            notes = _notes(slide)
            if body:
                elements.append(Element("paragraph", body, page=index, parser=self.name))
            elif repeated:
                warnings.append(f"第 {index} 页正文与上一页重复，已跳过重复正文")
            elif not step and not any(item.page == index and item.type == "table" for item in elements):
                image_count += _image_count(slide)
                elements.append(
                    Element(
                        "paragraph",
                        "本页主要是操作截图或图形，未能提取更多文字。",
                        page=index,
                        parser=self.name,
                        confidence=0.55,
                        metadata={"likely_screenshot": True},
                    )
                )
            if notes and notes != body:
                elements.append(Element("paragraph", f"备注：{notes}", page=index, parser=self.name, confidence=0.9))

        if not any(item.text.strip() for item in elements):
            raise ParseError("PPT 中没有提取到可用文字", parser=self.name)
        if image_count:
            warnings.append(
                f"检测到约 {image_count} 个图片形状；若开启 VISION_CAPTION_ENABLED，将在切分前用 Qwen 视觉模型转写"
            )

        document = Document(
            document_id=document_id or path.stem,
            filename=path.name,
            file_type="pptx",
            source=source or str(path),
            elements=assign_hierarchy(elements),
            warnings=warnings,
            metadata={"parser": self.name, "slide_count": len(presentation.slides)},
        )
        document.ensure_title()
        return document


def parse_pptx(path) -> list[Element]:
    return PptParser().parse(Path(path)).elements


def _title(slide) -> str:
    for shape in slide.shapes:
        if not getattr(shape, "has_text_frame", False):
            continue
        if getattr(shape, "is_placeholder", False) and shape.placeholder_format.type in TITLE_TYPES:
            return normalize(shape.text)
    return ""


def _lines(slide, title: str) -> list[str]:
    shapes = sorted(
        slide.shapes,
        key=lambda shape: (int(getattr(shape, "top", 0) or 0), int(getattr(shape, "left", 0) or 0)),
    )
    lines: list[str] = []
    for shape in shapes:
        if getattr(shape, "has_table", False):
            continue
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


def _tables(slide, page: int) -> list[Element]:
    elements: list[Element] = []
    for shape in slide.shapes:
        if not getattr(shape, "has_table", False):
            continue
        rows: list[list[str]] = []
        for row in shape.table.rows:
            rows.append([normalize(cell.text_frame.text if cell.text_frame else "") for cell in row.cells])
        text = table_to_retrieval_text(rows, table_name=f"幻灯片{page}表格", include_row_numbers=True)
        if not text:
            continue
        elements.append(
            Element(
                "table",
                text,
                page=page,
                parser="pptx",
                confidence=0.9,
                table_data=rows,
                metadata={"slide": page},
            )
        )
    return elements


def _split_step(lines: list[str]) -> tuple[str, list[str]]:
    if lines and STEP.match(lines[0]):
        return lines[0][:80], lines[1:]
    return "", lines


def _notes(slide) -> str:
    if not slide.has_notes_slide:
        return ""
    frame = slide.notes_slide.notes_text_frame
    return normalize(frame.text or "") if frame is not None else ""


def _image_count(slide) -> int:
    count = 0
    for shape in slide.shapes:
        shape_type = getattr(shape, "shape_type", None)
        if shape_type == MSO_SHAPE_TYPE.PICTURE:
            count += 1
    return count
