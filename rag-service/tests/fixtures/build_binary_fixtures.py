"""Generate binary fixtures for parser tests. Run: python tests/fixtures/build_binary_fixtures.py"""

from __future__ import annotations

from pathlib import Path

ROOT = Path(__file__).resolve().parent


def build_docx() -> None:
    from docx import Document

    document = Document()
    document.add_heading("Word 解析样例", level=1)
    document.add_heading("安装步骤", level=2)
    document.add_paragraph("先确认依赖已安装。")
    table = document.add_table(rows=2, cols=2)
    table.cell(0, 0).text = "组件"
    table.cell(0, 1).text = "状态"
    table.cell(1, 0).text = "解析器"
    table.cell(1, 1).text = "就绪"
    document.save(ROOT / "sample.docx")


def build_xlsx() -> None:
    from openpyxl import Workbook

    workbook = Workbook()
    sheet = workbook.active
    sheet.title = "员工"
    sheet["A1"] = "姓名"
    sheet["B1"] = "部门"
    sheet["C1"] = "工号"
    sheet["A2"] = "张三"
    sheet["B2"] = "研发"
    sheet["C2"] = 1001
    sheet.merge_cells("A3:C3")
    sheet["A3"] = "备注：测试合并单元格"
    second = workbook.create_sheet("汇总")
    second["A1"] = "指标"
    second["B1"] = "数值"
    second["A2"] = "文档数"
    second["B2"] = 3
    workbook.save(ROOT / "sample.xlsx")


def build_pptx() -> None:
    from pptx import Presentation
    from pptx.util import Inches, Pt

    presentation = Presentation()
    slide = presentation.slides.add_slide(presentation.slide_layouts[1])
    slide.shapes.title.text = "PPT 解析样例"
    body = slide.placeholders[1].text_frame
    body.text = "第一页说明本地 RAG 解析能力。"
    notes = slide.notes_slide.notes_text_frame
    notes.text = "备注：请保留幻灯片编号。"

    slide2 = presentation.slides.add_slide(presentation.slide_layouts[5])
    slide2.shapes.title.text = "数据页"
    rows, cols = 2, 2
    table = slide2.shapes.add_table(rows, cols, Inches(1), Inches(2), Inches(5), Inches(1.2)).table
    table.cell(0, 0).text = "字段"
    table.cell(0, 1).text = "值"
    table.cell(1, 0).text = "阶段"
    table.cell(1, 1).text = "2"
    for cell in (table.cell(0, 0), table.cell(0, 1), table.cell(1, 0), table.cell(1, 1)):
        for paragraph in cell.text_frame.paragraphs:
            paragraph.font.size = Pt(14)
    presentation.save(ROOT / "sample.pptx")


def build_pdf() -> None:
    import pymupdf

    doc = pymupdf.open()
    page = doc.new_page()
    page.insert_text((72, 72), "PDF 解析样例", fontsize=18)
    page.insert_text((72, 110), "1.1 背景", fontsize=14)
    page.insert_text((72, 140), "这是用于 PyMuPDF 结构解析的正文段落。", fontsize=11)
    page.insert_text((72, 170), "表格区域下方会尽量识别。", fontsize=11)
    # Simple visual table-like text
    page.insert_text((72, 220), "指标    数值", fontsize=11)
    page.insert_text((72, 240), "Recall  0.8", fontsize=11)
    doc.save(ROOT / "sample.pdf")
    doc.close()


if __name__ == "__main__":
    build_docx()
    build_xlsx()
    build_pptx()
    build_pdf()
    print("fixtures ready:", ROOT)
