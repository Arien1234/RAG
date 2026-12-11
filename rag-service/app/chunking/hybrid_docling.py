from __future__ import annotations

from pathlib import Path
from typing import Any

from app.chunking.models import ChunkRecord
from app.config import settings
from app.core.logging import get_logger

logger = get_logger(__name__)


def hybrid_chunker_available() -> bool:
    if not settings.docling_enabled:
        return False
    try:
        from docling.chunking import HybridChunker  # noqa: F401

        return True
    except Exception:
        return False


def chunk_with_docling_hybrid(
    path: Path,
    *,
    max_tokens: int,
) -> list[ChunkRecord] | None:
    """Optional Docling HybridChunker path.

    Returns None when unavailable so callers can fall back to structure-aware chunking.
    """
    if not hybrid_chunker_available():
        return None
    try:
        from docling.chunking import HybridChunker
        from docling.document_converter import DocumentConverter
    except Exception as error:
        logger.warning("docling hybrid import failed: %s", error)
        return None

    try:
        document = DocumentConverter().convert(str(path)).document
        chunker = HybridChunker()
        # API accepts max_tokens via tokenizer config in newer versions; keep call minimal.
        raw_chunks = list(chunker.chunk(dl_doc=document))
    except TypeError:
        try:
            raw_chunks = list(chunker.chunk(document))
        except Exception as error:
            logger.warning("docling hybrid chunk failed: %s", error)
            return None
    except Exception as error:
        logger.warning("docling hybrid chunk failed: %s", error)
        return None

    records: list[ChunkRecord] = []
    for index, chunk in enumerate(raw_chunks):
        text = ""
        try:
            text = chunker.contextualize(chunk=chunk)
        except Exception:
            text = getattr(chunk, "text", "") or str(chunk)
        meta: dict[str, Any] = {"strategy": "docling_hybrid", "index": index}
        headings = []
        chunk_meta = getattr(chunk, "meta", None)
        if chunk_meta is not None:
            headings = list(getattr(chunk_meta, "headings", None) or [])
            if headings:
                meta["headings"] = headings
        section = " / ".join(headings) if headings else None
        records.append(
            ChunkRecord(
                body=text.strip(),
                kind="paragraph",
                section=section,
                heading_path=headings,
                role="child",
                indexable=True,
                metadata=meta,
            )
        )
    records = [item for item in records if item.body.strip()]
    logger.info("docling hybrid produced %s chunks for %s", len(records), path.name)
    return records or None
