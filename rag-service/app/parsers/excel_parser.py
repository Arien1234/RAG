from __future__ import annotations

from pathlib import Path

from openpyxl import load_workbook
from openpyxl.worksheet.worksheet import Worksheet

from app.parsers.base import BaseParser, ParseError
from app.structure.elements import Document, Element
from app.structure.hierarchy import assign_hierarchy
from app.structure.table_text import table_to_retrieval_text


class ExcelParser(BaseParser):
    name = "xlsx"
    extensions = (".xlsx", ".xlsm")

    def parse(self, path: Path, *, document_id: str = "", source: str = "") -> Document:
        try:
            workbook = load_workbook(path, data_only=True)
        except Exception as error:
            raise ParseError(f"无法打开 Excel：{error}", parser=self.name, cause=error) from error

        elements: list[Element] = []
        warnings: list[str] = []
        sheet_count = len(workbook.worksheets)
        try:
            for sheet in workbook.worksheets:
                elements.append(
                    Element(
                        "heading",
                        sheet.title,
                        level=1,
                        confidence=1,
                        parser=self.name,
                        metadata={"sheet": sheet.title},
                    )
                )
                sheet_elements, sheet_warnings = _regions(sheet)
                elements.extend(sheet_elements)
                warnings.extend(sheet_warnings)
        finally:
            workbook.close()

        if not any(item.type == "table" and item.text.strip() for item in elements):
            raise ParseError("Excel 中没有提取到可用表格内容", parser=self.name)

        document = Document(
            document_id=document_id or path.stem,
            filename=path.name,
            file_type="xlsx",
            source=source or str(path),
            elements=assign_hierarchy(elements),
            warnings=warnings,
            metadata={"parser": self.name, "sheet_count": sheet_count},
        )
        document.ensure_title()
        return document


def parse_xlsx(path) -> list[Element]:
    return ExcelParser().parse(Path(path)).elements


def _regions(sheet: Worksheet) -> tuple[list[Element], list[str]]:
    filled = _filled(sheet)
    elements: list[Element] = []
    warnings: list[str] = []
    region: list[tuple[int, list[str]]] = []

    def flush() -> None:
        if not region:
            return
        start_row = region[0][0]
        rows = [cells for _, cells in region]
        text = table_to_retrieval_text(rows, sheet_name=sheet.title, start_row=start_row)
        if not text:
            region.clear()
            return
        elements.append(
            Element(
                "table",
                text,
                parser="xlsx",
                confidence=0.9,
                table_data=rows,
                metadata={
                    "sheet": sheet.title,
                    "start_row": start_row,
                    "end_row": region[-1][0],
                    "column_count": max((len(row) for row in rows), default=0),
                    "row_count": len(rows),
                    "merged_cells": _merged_ranges(sheet),
                },
            )
        )
        region.clear()

    previous = 0
    for row_index, cells in filled:
        if previous and row_index > previous + 1:
            flush()
        region.append((row_index, cells))
        previous = row_index
    flush()
    if not elements:
        warnings.append(f"工作表「{sheet.title}」没有可用数据区域")
    return elements, warnings


def _filled(sheet: Worksheet) -> list[tuple[int, list[str]]]:
    merged = _merged_values(sheet)
    rows: list[tuple[int, list[str]]] = []
    for row_index, row in enumerate(sheet.iter_rows(values_only=True), start=1):
        cells: list[str] = []
        for column, value in enumerate(row, start=1):
            chosen = merged.get((row_index, column), value)
            if chosen is None:
                cells.append("")
            else:
                cells.append(str(chosen).strip())
                # Preserve light type hints for later retrieval.
        if any(cells):
            rows.append((row_index, cells))
    return rows


def _merged_values(sheet: Worksheet) -> dict[tuple[int, int], str]:
    values: dict[tuple[int, int], str] = {}
    for merged in sheet.merged_cells.ranges:
        raw = sheet.cell(merged.min_row, merged.min_col).value
        text = "" if raw is None else str(raw).strip()
        for row in range(merged.min_row, merged.max_row + 1):
            for column in range(merged.min_col, merged.max_col + 1):
                values[(row, column)] = text
    return values


def _merged_ranges(sheet: Worksheet) -> list[str]:
    return [str(item) for item in sheet.merged_cells.ranges]
