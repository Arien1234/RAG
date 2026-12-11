import json
import secrets
from contextlib import asynccontextmanager
from pathlib import Path

from fastapi import Depends, FastAPI, Header, HTTPException
from fastapi.responses import StreamingResponse
from pydantic import BaseModel, Field

from app.api.chunking import router as chunking_router
from app.api.evaluation import router as evaluation_router
from app.api.health import router as health_router
from app.api.indexing import router as indexing_router
from app.config import settings
from app.core.logging import get_logger, setup_logging
from app.embedding import get_embedding_provider
from app.indexing import IndexService
from app.jobs import JobStore
from app.ollama_client import OllamaClient
from app.runtime import runtime
from app.runtime_settings import get_runtime_settings, update_runtime_settings
from app.service import RagService
from app.services.task_dispatch import TaskDispatcher
from app.vector_store import VectorStore

setup_logging(settings.log_level)
logger = get_logger(__name__)

ollama = OllamaClient()
store = VectorStore()
jobs = JobStore()
embedder = get_embedding_provider(ollama)
indexer = IndexService(store, embedder)
rag = RagService(ollama, store, jobs, embedder=embedder, indexer=indexer)
dispatcher = TaskDispatcher(rag, jobs)

runtime.ollama = ollama
runtime.store = store
runtime.jobs = jobs
runtime.embedder = embedder
runtime.indexer = indexer
runtime.rag = rag


@asynccontextmanager
async def lifespan(_: FastAPI):
    indexer.ensure()
    logger.info(
        "rag service started env=%s task_backend=%s chunk_strategy=%s embed=%s index_version=%s sparse=%s",
        settings.app_env,
        settings.rag_task_backend,
        settings.chunk_strategy,
        embedder.get_model_name(),
        embedder.get_index_version(),
        embedder.supports_sparse(),
    )
    yield
    await ollama.close()


app = FastAPI(title="RAG Service", version="0.7.0", lifespan=lifespan)
app.include_router(health_router)
app.include_router(chunking_router)
app.include_router(indexing_router)
app.include_router(evaluation_router)


def require_token(x_internal_token: str = Header(default="")) -> None:
    expected = settings.internal_token
    if not expected or not secrets.compare_digest(x_internal_token, expected):
        raise HTTPException(status_code=401, detail="内部调用凭证无效")


class IngestFileBody(BaseModel):
    document_id: str
    tenant_id: str
    kb_id: str
    source_name: str = Field(min_length=1, max_length=300)
    path: str


class IngestUrlBody(BaseModel):
    document_id: str
    tenant_id: str
    kb_id: str
    url: str = Field(min_length=1, max_length=2000)
    previous_hash: str | None = None
    force: bool = False


class HistoryMessage(BaseModel):
    role: str
    content: str


class ChatBody(BaseModel):
    tenant_id: str
    kb_id: str
    question: str = Field(min_length=1, max_length=4000)
    history: list[HistoryMessage] = []
    document_id: str | None = None
    debug: bool = False


class SourceBody(BaseModel):
    document_id: str = ""
    source_name: str = "未命名资料"
    page_number: int | None = None
    section: str | None = None
    content: str = ""
    score: float = 0
    chunk_id: str | None = None
    parent_id: str | None = None


class GenerateBody(ChatBody):
    sources: list[SourceBody] = []


class SettingsBody(BaseModel):
    chat_model: str | None = None
    temperature: float | None = None
    num_ctx: int | None = None
    keep_alive: str | None = None
    chunk_size: int | None = None
    chunk_overlap: int | None = None
    parent_chunk_tokens: int | None = None
    retrieval_top_k: int | None = None
    rerank_top_k: int | None = None
    history_turns: int | None = None
    min_source_score: float | None = None
    citation_overlap: bool | None = None


def checked_path(raw: str) -> Path:
    target = Path(raw).resolve()
    root = settings.uploads.resolve()
    if not target.is_relative_to(root):
        raise HTTPException(status_code=400, detail="文件路径不在上传目录中")
    if not target.is_file():
        raise HTTPException(status_code=400, detail="找不到要解析的文件")
    return target


@app.get("/v1/models", dependencies=[Depends(require_token)])
async def list_models() -> dict:
    from app.vision.status import annotate_models, clear_status_cache, describe_model_roster

    clear_status_cache()
    try:
        models = await ollama.list_models()
        ollama_ok = True
        ollama_error = None
    except Exception as error:
        models = []
        ollama_ok = False
        ollama_error = str(error)[:300]
    runtime = get_runtime_settings()
    installed = [str(item.get("name") or "") for item in models]
    roster = describe_model_roster(installed, runtime)
    roster["ollama_reachable"] = ollama_ok
    if ollama_error:
        roster["ollama_error"] = ollama_error
    annotated = annotate_models(models, roster)
    return {
        "models": annotated,
        "current": runtime,
        "vision": roster["vision"],
        "detection": {
            "chat": roster["chat"],
            "embed": roster["embed"],
            "vision": roster["vision"],
            "ollama_reachable": ollama_ok,
            "installed_count": len(installed),
            "ollama_error": ollama_error,
        },
    }


@app.get("/v1/settings", dependencies=[Depends(require_token)])
def read_settings() -> dict:
    return get_runtime_settings()


@app.put("/v1/settings", dependencies=[Depends(require_token)])
def write_settings(body: SettingsBody) -> dict:
    patch = {key: value for key, value in body.model_dump().items() if value is not None}
    return update_runtime_settings(patch)


@app.post("/v1/ingest", dependencies=[Depends(require_token)])
async def ingest_file(body: IngestFileBody) -> dict[str, str]:
    path = checked_path(body.path)
    return dispatcher.enqueue_file(
        document_id=body.document_id,
        tenant_id=body.tenant_id,
        kb_id=body.kb_id,
        source_name=body.source_name,
        path=path,
    )


@app.post("/v1/ingest-url", dependencies=[Depends(require_token)])
async def ingest_url(body: IngestUrlBody) -> dict[str, str]:
    return dispatcher.enqueue_url(
        document_id=body.document_id,
        tenant_id=body.tenant_id,
        kb_id=body.kb_id,
        url=body.url,
        previous_hash=body.previous_hash,
        force=body.force,
    )


@app.get("/v1/documents/{document_id}", dependencies=[Depends(require_token)])
def document_status(document_id: str) -> dict:
    found = jobs.get(document_id)
    if found is None:
        raise HTTPException(status_code=404, detail="没有这个处理任务")
    return found


@app.delete("/v1/documents/{document_id}", dependencies=[Depends(require_token)])
def delete_document(document_id: str, tenant_id: str, kb_id: str) -> dict[str, str]:
    content_hash = None
    preview_path = settings.processed / f"{document_id}.json"
    if preview_path.exists():
        try:
            preview = json.loads(preview_path.read_text(encoding="utf-8"))
            content_hash = (preview.get("index") or {}).get("content_hash")
        except Exception:
            content_hash = None
    indexer.delete_document(tenant_id, kb_id, document_id, content_hash=content_hash)
    for suffix in (".txt", ".json"):
        processed = settings.processed / f"{document_id}{suffix}"
        if processed.exists():
            processed.unlink()
    return {"status": "deleted"}


@app.post("/v1/retrieve", dependencies=[Depends(require_token)])
async def retrieve(body: ChatBody) -> dict:
    try:
        filters = {"document_id": body.document_id} if body.document_id else None
        result = await rag.retrieve(
            body.tenant_id,
            body.kb_id,
            body.question,
            filters=filters,
            debug=body.debug,
        )
    except ValueError as error:
        raise HTTPException(status_code=400, detail=str(error)) from error
    except Exception as error:
        raise HTTPException(status_code=502, detail=str(error)[:500]) from error
    if body.debug and isinstance(result, dict):
        return result
    return {"sources": result}


@app.post("/v1/generate/stream", dependencies=[Depends(require_token)])
async def generate_stream(body: GenerateBody) -> StreamingResponse:
    async def events():
        try:
            async for event in rag.generate_stream(
                body.question,
                [item.model_dump() for item in body.history],
                [item.model_dump() for item in body.sources],
            ):
                yield json.dumps(event, ensure_ascii=False) + "\n"
        except ValueError as error:
            yield json.dumps({"type": "error", "text": str(error)}, ensure_ascii=False) + "\n"
        except Exception as error:
            yield json.dumps({"type": "error", "text": str(error)[:500]}, ensure_ascii=False) + "\n"

    return StreamingResponse(
        events(),
        media_type="application/x-ndjson",
        headers={
            "Cache-Control": "no-cache, no-transform",
            "X-Accel-Buffering": "no",
            "Connection": "keep-alive",
        },
    )


@app.post("/v1/generate", dependencies=[Depends(require_token)])
async def generate(body: GenerateBody) -> dict:
    try:
        result = await rag.generate(
            body.question,
            [item.model_dump() for item in body.history],
            [item.model_dump() for item in body.sources],
        )
    except ValueError as error:
        raise HTTPException(status_code=400, detail=str(error)) from error
    except Exception as error:
        raise HTTPException(status_code=502, detail=str(error)[:500]) from error
    return {
        "answer": result["answer"],
        "refuse": result.get("refuse", False),
        "citation": result.get("citation"),
        "latency_ms": result.get("latency_ms"),
    }


@app.post("/v1/chat", dependencies=[Depends(require_token)])
async def chat(body: ChatBody) -> dict:
    try:
        return await rag.answer(
            body.tenant_id,
            body.kb_id,
            body.question,
            [item.model_dump() for item in body.history],
        )
    except ValueError as error:
        raise HTTPException(status_code=400, detail=str(error)) from error
    except Exception as error:
        raise HTTPException(status_code=502, detail=str(error)[:500]) from error
