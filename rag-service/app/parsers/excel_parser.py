from openpyxl import load_workbook

from app.structure.elements import Element


def parse_xlsx(path) -> list[Element]:
    workbook = load_workbook(path, data_only=True)
    elements: list[Element] = []
    try:
        for sheet in workbook.worksheets:
            elements.append(Element("heading", sheet.title, level=1, confidence=1, parser="xlsx"))
            elements.extend(_regions(sheet))
    finally:
        workbook.close()
    return elements


def _regions(sheet) -> list[Element]:
    filled = _filled(sheet)
    elements: list[Element] = []
    region: list[tuple[int, list[str]]] = []

    def flush() -> None:
        if not region:
            return
        header = region[0][1]
        lines = []
        for _, cells in region[1:]:
            pairs = [f"{header[index]}: {value}" for index, value in enumerate(cells) if value and index < len(header)]
            if pairs:
                lines.append(" | ".join(pairs))
        if not lines:
            lines.append(" | ".join(cell for cell in header if cell))
        elements.append(Element("table", "\n".join(lines), parser="xlsx", confidence=0.9))
        region.clear()

    previous = 0
    for row_index, cells in filled:
        if previous and row_index > previous + 1:
            flush()
        region.append((row_index, cells))
        previous = row_index
    flush()
    return elements


def _filled(sheet) -> list[tuple[int, list[str]]]:
    merged = _merged_values(sheet)
    rows: list[tuple[int, list[str]]] = []
    for row_index, row in enumerate(sheet.iter_rows(values_only=True), start=1):
        cells = []
        for column, value in enumerate(row, start=1):
            chosen = merged.get((row_index, column), value)
            cells.append("" if chosen is None else str(chosen).strip())
        if any(cells):
            rows.append((row_index, cells))
    return rows


def _merged_values(sheet) -> dict[tuple[int, int], str]:
    values: dict[tuple[int, int], str] = {}
    for merged in sheet.merged_cells.ranges:
        raw = sheet.cell(merged.min_row, merged.min_col).value
        text = "" if raw is None else str(raw).strip()
        for row in range(merged.min_row, merged.max_row + 1):
            for column in range(merged.min_col, merged.max_col + 1):
                values[(row, column)] = text
    return values
