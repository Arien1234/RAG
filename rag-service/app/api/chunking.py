from __future__ import annotations

from pathlib import Path

from fastapi import APIRouter, Depends, Header, HTTPException
from pydantic import BaseModel

from app.chunking import chunk_document, inspect_chunks, records_from_dicts, summarize_chunk_preview
from app.config import settings
from app.parsers import ParseError, load_document
from app.runtime_settings import get_runtime_settings
import secrets

router = APIRouter(prefix="/v1", tags=["chunking"])


def require_token(x_internal_token: str = Header(default="")) -> None:
    expected = settings.internal_token
    if not expected or not secrets.compare_digest(x_internal_token, expected):
        raise HTTPException(status_code=401, detail="内部调用凭证无效")


class ChunkInspectBody(BaseModel):
    path: str
    document_id: str = "inspect"
    chunk_size: int | None = None
    chunk_overlap: int | None = None
    parent_chunk_tokens: int | None = None
    strategy: str | None = None
    enable_parent_child: bool = True


@router.post("/chunk/inspect", dependencies=[Depends(require_token)])
def inspect_file(body: ChunkInspectBody) -> dict:
    path = Path(body.path).resolve()
    root = settings.uploads.resolve()
    # Allow fixtures/tests outside uploads only in development.
    if settings.app_env == "development":
        allowed = path.is_file()
    else:
        allowed = path.is_file() and path.is_relative_to(root)
    if not allowed:
        raise HTTPException(status_code=400, detail="文件路径无效或不存在")

    try:
        document = load_document(path, document_id=body.document_id, source=str(path))
    except ParseError as error:
        raise HTTPException(status_code=400, detail=error.message) from error

    runtime = get_runtime_settings()
    embedder = None
    if settings.semantic_chunking_enabled:
        from app.embedding import get_embedding_provider

        embedder = get_embedding_provider()
    try:
        chunked = chunk_document(
            document.elements,
            child_tokens=int(body.chunk_size or runtime["chunk_size"]),
            overlap_tokens=int(body.chunk_overlap or runtime["chunk_overlap"]),
            parent_tokens=int(body.parent_chunk_tokens or runtime.get("parent_chunk_tokens") or 1200),
            source_path=path,
            enable_parent_child=body.enable_parent_child,
            strategy=body.strategy or settings.chunk_strategy,
            embedder=embedder,
        )
    finally:
        if embedder is not None and hasattr(embedder, "close"):
            import asyncio

            from app.chunking.semantic.async_embed import run_coro_sync

            close = getattr(embedder, "close")
            maybe = close()
            if asyncio.iscoroutine(maybe):
                run_coro_sync(maybe)

    return {
        "document": {
            "documentId": document.document_id,
            "filename": document.filename,
            "fileType": document.file_type,
            "title": document.title,
            "warnings": document.warnings,
            "elementCount": len(document.elements),
        },
        "strategy": chunked["strategy"],
        "params": chunked["params"],
        "semanticStats": chunked.get("semantic_stats") or [],
        "quality": chunked["quality"],
        "chunks": summarize_chunk_preview(chunked["chunks"]),
        "stats": {
            "parents": len(chunked["parents"]),
            "children": len(chunked["children"]),
            "indexable": sum(1 for item in chunked["chunks"] if item.indexable),
        },
    }


@router.get("/documents/{document_id}/chunk-quality", dependencies=[Depends(require_token)])
def document_chunk_quality(document_id: str) -> dict:
    import json

    path = settings.processed / f"{document_id}.json"
    if not path.exists():
        raise HTTPException(status_code=404, detail="还没有切分预览")
    preview = json.loads(path.read_text(encoding="utf-8"))
    if preview.get("quality"):
        return {
            "document_id": document_id,
            "quality": preview["quality"],
            "chunkStrategy": preview.get("chunkStrategy"),
            "chunkParams": preview.get("chunkParams"),
            "chunkCount": len(preview.get("chunks") or []),
        }

    elements_raw = ((preview.get("document") or {}).get("elements")) or []
    from app.structure.elements import Element

    elements = [
        Element(
            type=str(item.get("type") or "paragraph"),
            text=str(item.get("text") or ""),
            level=int(item.get("level") or 0),
            page=item.get("page"),
            order=int(item.get("order") or 0),
            element_id=str(item.get("elementId") or ""),
            section_path=list(item.get("sectionPath") or []),
            parent_id=item.get("parentId"),
            table_data=item.get("tableData"),
            metadata=dict(item.get("metadata") or {}),
        )
        for item in elements_raw
    ]
    records = records_from_dicts(
        [
            {
                "body": item.get("content"),
                "kind": item.get("kind"),
                "section": item.get("section"),
                "page_number": item.get("page"),
                "role": item.get("role") or "child",
                "chunk_id": item.get("chunkId") or "",
                "parent_id": item.get("parentId"),
                "heading_path": item.get("headingPath") or [],
                "element_ids": item.get("elementIds") or [],
                "token_count": item.get("tokens") or 0,
                "indexable": item.get("indexable", True),
                "metadata": item.get("metadata") or {},
            }
            for item in (preview.get("chunks") or [])
        ]
    )
    runtime = get_runtime_settings()
    quality = inspect_chunks(records, elements, max_tokens=int(runtime["chunk_size"]))
    return {
        "document_id": document_id,
        "quality": quality,
        "chunkCount": len(records),
        "recomputed": True,
    }
