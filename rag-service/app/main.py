import asyncio
import secrets
from contextlib import asynccontextmanager
from pathlib import Path

from fastapi import Depends, FastAPI, Header, HTTPException
from pydantic import BaseModel, Field

from app.config import settings
from app.jobs import JobStore
from app.ollama_client import OllamaClient
from app.service import RagService
from app.vector_store import VectorStore

ollama = OllamaClient()
store = VectorStore()
jobs = JobStore()
rag = RagService(ollama, store, jobs)


@asynccontextmanager
async def lifespan(_: FastAPI):
    store.ensure()
    yield
    await ollama.close()


app = FastAPI(title="RAG Service", version="0.1.0", lifespan=lifespan)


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


class SourceBody(BaseModel):
    document_id: str = ""
    source_name: str = "未命名资料"
    page_number: int | None = None
    section: str | None = None
    content: str = ""
    score: float = 0


class GenerateBody(ChatBody):
    sources: list[SourceBody] = []


def track(coroutine) -> None:
    tasks: set[asyncio.Task] = getattr(app.state, "tasks", set())
    app.state.tasks = tasks
    task = asyncio.create_task(coroutine)
    tasks.add(task)
    task.add_done_callback(tasks.discard)


def checked_path(raw: str) -> Path:
    target = Path(raw).resolve()
    root = settings.uploads.resolve()
    if not target.is_relative_to(root):
        raise HTTPException(status_code=400, detail="文件路径不在上传目录中")
    if not target.is_file():
        raise HTTPException(status_code=400, detail="找不到要解析的文件")
    return target


@app.get("/health")
def health() -> dict[str, str]:
    return {"status": "ok", "service": "rag"}


@app.post("/v1/ingest", dependencies=[Depends(require_token)])
async def ingest_file(body: IngestFileBody) -> dict[str, str]:
    path = checked_path(body.path)
    jobs.put(body.document_id, {"status": "processing", "chunk_count": 0, "error": None, "source_name": body.source_name})
    track(rag.ingest_path(body.document_id, body.tenant_id, body.kb_id, body.source_name, path))
    return {"document_id": body.document_id, "status": "processing"}


@app.post("/v1/ingest-url", dependencies=[Depends(require_token)])
async def ingest_url(body: IngestUrlBody) -> dict[str, str]:
    jobs.put(body.document_id, {"status": "processing", "chunk_count": 0, "error": None, "source_name": body.url})
    track(rag.ingest_url(body.document_id, body.tenant_id, body.kb_id, body.url, body.previous_hash, body.force))
    return {"document_id": body.document_id, "status": "processing"}


@app.get("/v1/documents/{document_id}", dependencies=[Depends(require_token)])
def document_status(document_id: str) -> dict:
    found = jobs.get(document_id)
    if found is None:
        raise HTTPException(status_code=404, detail="没有这个处理任务")
    return found


@app.delete("/v1/documents/{document_id}", dependencies=[Depends(require_token)])
def delete_document(document_id: str, tenant_id: str, kb_id: str) -> dict[str, str]:
    store.delete_document(tenant_id, kb_id, document_id)
    for suffix in (".txt", ".json"):
        processed = settings.processed / f"{document_id}{suffix}"
        if processed.exists():
            processed.unlink()
    return {"status": "deleted"}


@app.post("/v1/retrieve", dependencies=[Depends(require_token)])
async def retrieve(body: ChatBody) -> dict:
    try:
        sources = await rag.retrieve(body.tenant_id, body.kb_id, body.question)
    except ValueError as error:
        raise HTTPException(status_code=400, detail=str(error)) from error
    except Exception as error:
        raise HTTPException(status_code=502, detail=str(error)[:500]) from error
    return {"sources": sources}


@app.post("/v1/generate", dependencies=[Depends(require_token)])
async def generate(body: GenerateBody) -> dict:
    try:
        answer = await rag.generate(
            body.question,
            [item.model_dump() for item in body.history],
            [item.model_dump() for item in body.sources],
        )
    except ValueError as error:
        raise HTTPException(status_code=400, detail=str(error)) from error
    except Exception as error:
        raise HTTPException(status_code=502, detail=str(error)[:500]) from error
    return {"answer": answer}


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
