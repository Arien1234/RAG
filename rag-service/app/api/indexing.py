from __future__ import annotations

import json
import secrets
from pathlib import Path

from fastapi import APIRouter, Depends, Header, HTTPException
from pydantic import BaseModel, Field

from app.config import settings
from app.indexing import chunks_content_hash, file_content_hash
from app.indexing.version import load_index_meta, model_changed
from app.runtime import runtime

router = APIRouter(prefix="/v1", tags=["indexing"])


def require_token(x_internal_token: str = Header(default="")) -> None:
    expected = settings.internal_token
    if not expected or not secrets.compare_digest(x_internal_token, expected):
        raise HTTPException(status_code=401, detail="内部调用凭证无效")


class DuplicateBody(BaseModel):
    tenant_id: str
    kb_id: str
    path: str | None = None
    content_hash: str | None = None


class RebuildBody(BaseModel):
    tenant_id: str
    kb_id: str
    source_name: str = Field(default="")


def _indexer():
    if runtime.indexer is None:
        raise HTTPException(status_code=503, detail="索引服务尚未就绪")
    return runtime.indexer


@router.get("/index/meta", dependencies=[Depends(require_token)])
def index_meta() -> dict:
    return _indexer().meta()


@router.post("/index/check-duplicate", dependencies=[Depends(require_token)])
def check_duplicate(body: DuplicateBody) -> dict:
    digest = body.content_hash
    if not digest and body.path:
        path = Path(body.path)
        if not path.is_file():
            raise HTTPException(status_code=400, detail="文件不存在")
        digest = file_content_hash(path)
    if not digest:
        raise HTTPException(status_code=400, detail="需要 path 或 content_hash")
    return _indexer().check_duplicate(body.tenant_id, body.kb_id, digest)


@router.post("/documents/{document_id}/reindex", dependencies=[Depends(require_token)])
async def reindex_document(document_id: str, body: RebuildBody) -> dict:
    """Rebuild vectors from processed preview chunks (no re-parse)."""
    preview_path = settings.processed / f"{document_id}.json"
    if not preview_path.exists():
        raise HTTPException(status_code=404, detail="没有切分预览，请重新上传或重新切分")
    preview = json.loads(preview_path.read_text(encoding="utf-8"))
    chunks = preview.get("chunks") or []
    pieces = []
    for item in chunks:
        if item.get("indexable") is False or item.get("role") == "parent":
            continue
        body_text = str(item.get("content") or "")
        section = item.get("section")
        content = body_text
        if section and body_text and not body_text.startswith(str(section)):
            content = f"{section}\n{body_text}"
        pieces.append(
            {
                "content": content,
                "body": body_text,
                "page_number": item.get("page"),
                "section": section,
                "kind": item.get("kind") or "paragraph",
                "role": item.get("role") or "child",
                "chunk_id": item.get("chunkId") or item.get("chunk_id"),
                "parent_id": item.get("parentId") or item.get("parent_id"),
                "token_count": item.get("tokens") or item.get("token_count"),
                "indexable": True,
                "heading_path": item.get("headingPath") or item.get("heading_path") or [],
            }
        )
    if not pieces:
        raise HTTPException(status_code=400, detail="预览中没有可索引片段")
    indexer = _indexer()
    content_hash = (preview.get("index") or {}).get("content_hash") or chunks_content_hash(pieces)
    result = await indexer.rebuild_document(
        document_id=document_id,
        tenant_id=body.tenant_id,
        kb_id=body.kb_id,
        source_name=body.source_name or str(preview.get("sourceName") or document_id),
        pieces=pieces,
        content_hash=content_hash,
    )
    preview["index"] = result
    preview_path.write_text(json.dumps(preview, ensure_ascii=False, indent=2), encoding="utf-8")
    return result


@router.get("/documents/{document_id}/reembed-needed", dependencies=[Depends(require_token)])
def reembed_needed(document_id: str) -> dict:
    preview_path = settings.processed / f"{document_id}.json"
    preview = None
    if preview_path.exists():
        preview = json.loads(preview_path.read_text(encoding="utf-8"))
    return {
        "document_id": document_id,
        "needed": _indexer().needs_reembed(preview),
        "model_changed": model_changed(),
        "current": load_index_meta(),
        "document_index": (preview or {}).get("index"),
    }
