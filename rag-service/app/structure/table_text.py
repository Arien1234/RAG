from __future__ import annotations


def table_to_retrieval_text(
    rows: list[list[str]],
    *,
    sheet_name: str | None = None,
    table_name: str | None = None,
    start_row: int = 1,
    include_row_numbers: bool = True,
) -> str:
    """Convert structured table rows into retrieval-friendly text.

    Header row is repeated conceptually by emitting ``column: value`` pairs
    so field-to-value relationships survive chunking.
    """
    cleaned = [[(cell or "").strip() for cell in row] for row in rows]
    cleaned = [row for row in cleaned if any(row)]
    if not cleaned:
        return ""

    header = cleaned[0]
    header = [cell or f"列{index}" for index, cell in enumerate(header, start=1)]
    lines: list[str] = []
    if sheet_name:
        lines.append(f"工作表: {sheet_name}")
    if table_name:
        lines.append(f"表格: {table_name}")
    lines.append("列: " + " | ".join(header))

    for offset, row in enumerate(cleaned[1:], start=1):
        pairs: list[str] = []
        for index, value in enumerate(row):
            if not value:
                continue
            column = header[index] if index < len(header) else f"列{index + 1}"
            pairs.append(f"{column}: {value}")
        if not pairs:
            continue
        prefix = f"行{start_row + offset}: " if include_row_numbers else ""
        lines.append(prefix + " | ".join(pairs))
    return "\n".join(lines)
