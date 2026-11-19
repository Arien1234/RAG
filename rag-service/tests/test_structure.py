from app.chunking import build_chunks
from app.parsers.markdown_parser import parse_markdown
from app.structure.elements import Element
from app.structure.heading import heading_level
from app.structure.hierarchy import assign_hierarchy


def test_heading_levels() -> None:
    assert heading_level("第一章 项目介绍") == 1
    assert heading_level("1.1 项目背景") == 2
    assert heading_level("1.1.1 研究意义") == 3
    assert heading_level("人工智能技术正在快速发展，覆盖多个行业。") is None


def test_markdown_tree_and_chunks() -> None:
    elements = assign_hierarchy(
        parse_markdown("# 第一章 项目介绍\n\n## 1.1 项目背景\n\n人工智能技术正在快速发展。\n\n## 1.2 项目目标\n\n本项目主要实现检索。\n")
    )
    body = next(item for item in elements if item.type == "paragraph" and "快速发展" in item.text)
    assert body.section_path == ["第一章 项目介绍", "1.1 项目背景"]
    chunks = build_chunks(elements, 700, 100)
    assert chunks[0]["section"] == "第一章 项目介绍 / 1.1 项目背景"
    assert "人工智能技术正在快速发展。" in chunks[0]["content"]
    assert chunks[1]["section"] == "第一章 项目介绍 / 1.2 项目目标"


def test_hierarchy_assigns_parent() -> None:
    elements = assign_hierarchy(
        [
            Element("heading", "第二章 系统设计", level=1),
            Element("heading", "2.1 系统架构", level=2),
            Element("paragraph", "系统采用前后端分离架构。"),
        ]
    )
    assert elements[2].parent_id == elements[1].element_id
    assert elements[1].parent_id == elements[0].element_id


def test_docx_bold_and_command_steps() -> None:
    from tempfile import TemporaryDirectory
    from pathlib import Path

    from docx import Document

    from app.parsers.word_parser import parse_docx

    document = Document()
    document.add_heading("安装", level=1)
    title = document.add_paragraph()
    title.add_run("开始下载").bold = True
    document.add_paragraph("wsl --install --no-distribution")
    document.add_heading("部署", level=1)
    document.add_paragraph("停止容器")
    document.add_paragraph("docker compose down")
    document.add_paragraph("服务器返回无效或不可识别的响应，这段说明不应该变成标题。")
    with TemporaryDirectory() as directory:
        path = Path(directory) / "note.docx"
        document.save(path)
        headings = [item.text for item in parse_docx(path) if item.type == "heading"]
    assert headings == ["安装", "开始下载", "部署", "停止容器"]


def test_pptx_keeps_steps_on_their_own_slides() -> None:
    from tempfile import TemporaryDirectory
    from pathlib import Path

    from pptx import Presentation

    from app.chunking import build_chunks
    from app.parsers.ppt_parser import parse_pptx

    presentation = Presentation()
    cover = presentation.slides.add_slide(presentation.slide_layouts[0])
    cover.shapes.title.text = "环境搭建"
    topic = presentation.slides.add_slide(presentation.slide_layouts[1])
    topic.shapes.title.text = "安装 Ubuntu"
    topic.placeholders[1].text = "步骤1：打开功能\n勾选虚拟化"
    repeat = presentation.slides.add_slide(presentation.slide_layouts[1])
    repeat.shapes.title.text = "安装 Ubuntu"
    repeat.placeholders[1].text = "步骤1：打开功能\n勾选虚拟化"
    command = presentation.slides.add_slide(presentation.slide_layouts[1])
    command.shapes.title.text = "安装 Ubuntu"
    command.placeholders[1].text = "wsl --install"
    with TemporaryDirectory() as directory:
        path = Path(directory) / "lesson.pptx"
        presentation.save(path)
        elements = assign_hierarchy(parse_pptx(path))
        chunks = build_chunks(elements, 700, 100)
    sections = [chunk["section"] for chunk in chunks]
    assert sections[0] == "环境搭建"
    assert "安装 Ubuntu / 步骤1：打开功能" in sections
    assert any(chunk["page_number"] == 4 and "wsl --install" in chunk["body"] for chunk in chunks)
    assert sum("勾选虚拟化" in chunk["body"] for chunk in chunks) == 1
