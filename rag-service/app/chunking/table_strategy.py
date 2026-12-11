from __future__ import annotations

from app.chunking.models import ChunkRecord
from app.chunking.tokens import count_tokens
from app.structure.elements import Element, section_label
from app.structure.table_text import table_to_retrieval_text
from app.text_processing import normalize


def chunk_table(
    element: Element,
    *,
    max_tokens: int,
    overlap_rows: int = 1,
) -> list[ChunkRecord]:
    """Split tables by rows while repeating headers."""
    path = section_label(element.section_path)
    heading_path = list(element.section_path)
    rows = element.table_data
    if not rows or len(rows) < 2:
        body = normalize(element.text)
        if not body:
            return []
        return [
            ChunkRecord(
                body=body,
                kind="table",
                section=path,
                page_number=element.page,
                heading_path=heading_path,
                element_ids=[element.element_id] if element.element_id else [],
                metadata={"strategy": "table_plain"},
            )
        ]

    header = rows[0]
    data_rows = rows[1:]
    sheet = (element.metadata or {}).get("sheet")
    table_name = (element.metadata or {}).get("table_name")
    chunks: list[ChunkRecord] = []
    batch: list[list[str]] = []
    start_row = int((element.metadata or {}).get("start_row") or 1)

    def flush(batch_rows: list[list[str]], row_offset: int) -> None:
        if not batch_rows:
            return
        matrix = [header, *batch_rows]
        body = table_to_retrieval_text(
            matrix,
            sheet_name=sheet,
            table_name=table_name,
            start_row=start_row + row_offset,
            include_row_numbers=True,
        )
        if not body:
            return
        chunks.append(
            ChunkRecord(
                body=body,
                kind="table",
                section=path,
                page_number=element.page,
                heading_path=heading_path,
                element_ids=[element.element_id] if element.element_id else [],
                metadata={
                    "strategy": "table_rows",
                    "row_count": len(batch_rows),
                    "header": header,
                    "has_table_data": True,
                },
            )
        )

    row_offset = 0
    index = 0
    while index < len(data_rows):
        batch = [data_rows[index]]
        # Grow batch while under token budget.
        cursor = index + 1
        while cursor < len(data_rows):
            trial = [header, *batch, data_rows[cursor]]
            text = table_to_retrieval_text(trial, sheet_name=sheet, table_name=table_name)
            if count_tokens(text) > max_tokens and batch:
                break
            batch.append(data_rows[cursor])
            cursor += 1
        flush(batch, row_offset)
        if cursor >= len(data_rows):
            break
        # Overlap last N rows into the next window; always advance.
        overlap = min(overlap_rows, max(0, len(batch) - 1))
        next_index = cursor - overlap
        if next_index <= index:
            next_index = cursor
        index = next_index
        row_offset = index

    return chunks
