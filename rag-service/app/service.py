import json
from pathlib import Path

from app.chunking import chunk_document
from app.config import settings
from app.embedding import EmbeddingProvider, get_embedding_provider
from app.indexing import IndexService, chunks_content_hash, file_content_hash
from app.generation import GenerationPipeline
from app.jobs import JobStore
from app.ollama_client import OllamaClient
from app.parsers import ParseError, load_document
from app.retrieval import HybridRetriever
from app.runtime_settings import get_runtime_settings
from app.structure.elements import Document
from app.structure.hierarchy import outline, structure_counts
from app.vector_store import VectorStore
from app.web.chunking import build_web_chunks
from app.web.extract import page_from_html
from app.web.fetch import fetch_html


class RagService:
    def __init__(
        self,
        ollama: OllamaClient,
        store: VectorStore,
        jobs: JobStore,
        embedder: EmbeddingProvider | None = None,
        indexer: IndexService | None = None,
        retriever: HybridRetriever | None = None,
        generator: GenerationPipeline | None = None,
    ) -> None:
        self.ollama = ollama
        self.store = store
        self.jobs = jobs
        self.embedder = embedder or get_embedding_provider(ollama)
        self.indexer = indexer or IndexService(store, self.embedder)
        self.retriever = retriever or HybridRetriever(store, self.embedder)
        self.generator = generator or GenerationPipeline(ollama)

    async def ingest_path(self, document_id: str, tenant_id: str, kb_id: str, source_name: str, path: Path) -> None:
        def loader() -> Document:
            try:
                return load_document(path, document_id=document_id, source=source_name)
            except ParseError as error:
                raise ValueError(error.message) from error

        await self._run(document_id, tenant_id, kb_id, source_name, loader)

    async def ingest_url(self, document_id: str, tenant_id: str, kb_id: str, url: str, previous_hash: str | None = None, force: bool = False) -> None:
        self.jobs.put(document_id, {"status": "processing", "chunk_count": 0, "error": None, "source_name": url})
        try:
            downloaded, final_url = fetch_html(url)
            page = page_from_html(downloaded, final_url)
            if not force and previous_hash and previous_hash == page.content_hash:
                self.jobs.put(
                    document_id,
                    {
                        "status": "completed",
                        "chunk_count": self._saved_chunk_count(document_id),
                        "error": None,
                        "source_name": url,
                    },
                )
                return
            runtime = get_runtime_settings()
            # Keep DOM/web packing, then attach parent-child + quality on the same elements.
            web_pieces = build_web_chunks(page, runtime["chunk_size"], runtime["chunk_overlap"])
            if not web_pieces:
                raise ValueError("没有提取到可读正文")
            chunked = chunk_document(
                page.elements,
                child_tokens=int(runtime["chunk_size"]),
                overlap_tokens=int(runtime["chunk_overlap"]),
                parent_tokens=int(runtime.get("parent_chunk_tokens") or 1200),
                enable_parent_child=settings.parent_child_enabled,
                strategy="structure",
                embedder=self.embedder,
            )
            # Prefer structure parent-child children; preserve web metadata by section match.
            web_by_section = {str(item.get("section") or ""): item for item in web_pieces}
            pieces = []
            for item in chunked["chunks"]:
                payload = item.as_ingest_piece()
                related = web_by_section.get(str(payload.get("section") or ""))
                if related:
                    for key in ("url", "canonical_url", "content_hash", "links", "heading_path"):
                        if related.get(key) is not None:
                            payload[key] = related[key]
                else:
                    payload["url"] = page.url
                    payload["canonical_url"] = page.canonical_url
                    payload["content_hash"] = page.content_hash
                pieces.append(payload)
            index_pieces = [item for item in pieces if item.get("indexable", True)]
            truncated = False
            if len(index_pieces) > settings.max_chunks:
                index_pieces = index_pieces[: settings.max_chunks]
                truncated = True
            index_info = await self._embed_and_store(document_id, tenant_id, kb_id, url, index_pieces)
            self._write_preview(
                document_id,
                url,
                page.elements,
                pieces,
                page.preview(),
                quality=chunked.get("quality"),
                chunk_params=chunked.get("params"),
                chunk_strategy="web_structure_parent_child",
                index_info=index_info,
            )
            processed = settings.processed / f"{document_id}.txt"
            processed.write_text("\n\n".join(piece["content"] for piece in index_pieces), encoding="utf-8")
            self.jobs.put(
                document_id,
                {
                    "status": "completed",
                    "chunk_count": len(index_pieces),
                    "error": (
                        f"文本较长：仅索引了前 {settings.max_chunks} 个可检索片段，超出部分未入库。"
                        "请拆分文档或调高 MAX_CHUNKS 后重新入库。"
                        if truncated
                        else None
                    ),
                    "source_name": url,
                },
            )
        except Exception as error:
            try:
                self.store.delete_document(tenant_id, kb_id, document_id)
            except Exception:
                pass
            self.jobs.put(
                document_id,
                {"status": "failed", "chunk_count": 0, "error": str(error)[:500], "source_name": url},
            )

    async def _run(self, document_id: str, tenant_id: str, kb_id: str, source_name: str, loader) -> None:
        self.jobs.put(document_id, {"status": "processing", "chunk_count": 0, "error": None, "source_name": source_name})
        try:
            loaded = loader()
            if isinstance(loaded, Document):
                document = loaded
                elements = document.elements
            else:
                document = None
                elements = loaded
            runtime = get_runtime_settings()
            source_path = document.source if document and Path(str(document.source)).exists() else None
            chunked = chunk_document(
                elements,
                child_tokens=int(runtime["chunk_size"]),
                overlap_tokens=int(runtime["chunk_overlap"]),
                parent_tokens=int(runtime.get("parent_chunk_tokens") or 1200),
                source_path=source_path,
                enable_parent_child=settings.parent_child_enabled,
                strategy=settings.chunk_strategy,
                embedder=self.embedder,
            )
            all_pieces = [item.as_ingest_piece() for item in chunked["chunks"]]
            index_pieces = [item for item in all_pieces if item.get("indexable", True)]
            if not index_pieces:
                raise ValueError("没有提取到可用文本")
            truncated = False
            if len(index_pieces) > settings.max_chunks:
                keep_ids = {item["chunk_id"] for item in index_pieces[: settings.max_chunks]}
                index_pieces = [item for item in index_pieces if item["chunk_id"] in keep_ids]
                all_pieces = [
                    item
                    for item in all_pieces
                    if item.get("role") == "parent" or item["chunk_id"] in keep_ids
                ]
                truncated = True
            file_hash = None
            if document is not None:
                source_path = Path(str(document.source))
                if source_path.exists() and source_path.is_file():
                    file_hash = file_content_hash(source_path)
                    dup = self.indexer.check_duplicate(tenant_id, kb_id, file_hash)
                    if dup.get("duplicate"):
                        hit = dup.get("redis_hit") or (dup.get("qdrant_hits") or [{}])[0]
                        existing_id = str((hit or {}).get("document_id") or "")
                        if existing_id and existing_id != document_id:
                            self.jobs.put(
                                document_id,
                                {
                                    "status": "failed",
                                    "chunk_count": 0,
                                    "error": f"重复文件：相同内容已存在于文档 {existing_id}",
                                    "source_name": source_name,
                                    "duplicate_of": existing_id,
                                    "content_hash": file_hash,
                                },
                            )
                            return
            index_info = await self._embed_and_store(
                document_id,
                tenant_id,
                kb_id,
                source_name,
                index_pieces,
                content_hash=file_hash or chunks_content_hash(index_pieces),
            )
            preview_params = dict(chunked.get("params") or {})
            if chunked.get("semantic_stats"):
                preview_params["semantic_stats"] = chunked["semantic_stats"]
            self._write_preview(
                document_id,
                source_name,
                elements,
                all_pieces,
                document=document,
                quality=chunked.get("quality"),
                chunk_params=preview_params,
                chunk_strategy=chunked.get("strategy"),
                index_info=index_info,
            )
            processed = settings.processed / f"{document_id}.txt"
            processed.write_text("\n\n".join(piece["content"] for piece in index_pieces), encoding="utf-8")
            warning = None
            if truncated:
                warning = (
                    f"文本较长：仅索引了前 {settings.max_chunks} 个可检索片段，超出部分未入库。"
                    "请拆分文档或调高 MAX_CHUNKS 后重新入库。"
                )
            elif document and document.warnings:
                warning = "；".join(document.warnings)[:500]
            quality = chunked.get("quality") or {}
            if quality and not quality.get("ok") and not warning:
                warning = f"切分质量告警 {quality.get('issue_count')} 项"
            self.jobs.put(
                document_id,
                {
                    "status": "completed",
                    "chunk_count": len(index_pieces),
                    "error": warning,
                    "source_name": source_name,
                },
            )
        except Exception as error:
            try:
                self.store.delete_document(tenant_id, kb_id, document_id)
            except Exception:
                pass
            self.jobs.put(
                document_id,
                {"status": "failed", "chunk_count": 0, "error": str(error)[:500], "source_name": source_name},
            )

    def _saved_chunk_count(self, document_id: str) -> int:
        path = settings.processed / f"{document_id}.json"
        if not path.exists():
            return 0
        saved = json.loads(path.read_text(encoding="utf-8"))
        return len(saved.get("chunks") or [])

    def _write_preview(
        self,
        document_id: str,
        source_name: str,
        elements,
        pieces: list[dict],
        web: dict | None = None,
        document: Document | None = None,
        quality: dict | None = None,
        chunk_params: dict | None = None,
        chunk_strategy: str | None = None,
        index_info: dict | None = None,
    ) -> None:
        preview = {
            "sourceName": source_name,
            "counts": structure_counts(elements),
            "outline": outline(elements),
            "chunkStrategy": chunk_strategy,
            "chunkParams": chunk_params,
            "quality": quality,
            "index": index_info,
            "chunks": [
                {
                    "index": index,
                    "section": piece["section"],
                    "page": piece["page_number"],
                    "kind": piece["kind"],
                    "content": piece["body"],
                    "role": piece.get("role") or "child",
                    "chunkId": piece.get("chunk_id"),
                    "parentId": piece.get("parent_id"),
                    "tokens": piece.get("token_count"),
                    "indexable": piece.get("indexable", True),
                    **({"links": piece["links"]} if piece.get("links") else {}),
                    **({"headingPath": piece["heading_path"]} if piece.get("heading_path") else {}),
                    **({"elementIds": piece["element_ids"]} if piece.get("element_ids") else {}),
                    **({"metadata": piece["metadata"]} if piece.get("metadata") else {}),
                }
                for index, piece in enumerate(pieces)
            ],
        }
        if document is not None:
            preview["document"] = {
                "documentId": document.document_id,
                "filename": document.filename,
                "fileType": document.file_type,
                "title": document.title,
                "source": document.source,
                "metadata": document.metadata,
                "warnings": document.warnings,
                "elements": [
                    {
                        "elementId": item.element_id,
                        "type": item.type,
                        "text": item.text,
                        "level": item.level,
                        "page": item.page,
                        "sectionPath": item.section_path,
                        "parentId": item.parent_id,
                        "order": item.order,
                        "parser": item.parser,
                        "confidence": item.confidence,
                        "tableData": item.table_data,
                        "metadata": item.metadata,
                    }
                    for item in elements
                ],
            }
        if web:
            preview["web"] = web
        target = settings.processed / f"{document_id}.json"
        target.write_text(json.dumps(preview, ensure_ascii=False, indent=2), encoding="utf-8")

    async def _embed_and_store(
        self,
        document_id: str,
        tenant_id: str,
        kb_id: str,
        source_name: str,
        pieces: list[dict],
        content_hash: str | None = None,
    ) -> dict:
        return await self.indexer.index_chunks(
            document_id=document_id,
            tenant_id=tenant_id,
            kb_id=kb_id,
            source_name=source_name,
            pieces=pieces,
            content_hash=content_hash,
            replace=True,
        )

    async def retrieve(
        self,
        tenant_id: str,
        kb_id: str,
        question: str,
        *,
        filters: dict | None = None,
        debug: bool = False,
    ) -> list[dict] | dict:
        runtime = get_runtime_settings()
        result = await self.retriever.retrieve(
            tenant_id=tenant_id,
            kb_id=kb_id,
            question=question,
            retrieval_top_k=int(runtime["retrieval_top_k"]),
            rerank_top_k=int(runtime["rerank_top_k"]),
            filters=filters,
        )
        if debug:
            return result
        return result["sources"]

    async def generate_stream(self, question: str, history: list[dict[str, str]], sources: list[dict]):
        async for event in self.generator.generate_stream(question, history, sources):
            yield event

    async def generate(self, question: str, history: list[dict[str, str]], sources: list[dict]) -> dict:
        return await self.generator.generate(question, history, sources)

    async def answer(self, tenant_id: str, kb_id: str, question: str, history: list[dict[str, str]]) -> dict:
        sources = await self.retrieve(tenant_id, kb_id, question)
        result = await self.generate(question, history, sources)
        return {
            "answer": result["answer"],
            "sources": sources,
            "refuse": result.get("refuse", False),
            "citation": result.get("citation"),
            "latency_ms": result.get("latency_ms"),
        }
