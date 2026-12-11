from __future__ import annotations

import asyncio
import logging
import time
from typing import Any, AsyncIterator

from app.generation.citations import strip_invalid_citations, validate_citations
from app.generation.context import prepare_sources
from app.generation.intent import detect_intent
from app.generation.prompt import build_messages
from app.generation.refuse import should_refuse
from app.ollama_client import OllamaClient
from app.runtime_settings import get_runtime_settings

logger = logging.getLogger(__name__)


class GenerationPipeline:
    def __init__(self, ollama: OllamaClient) -> None:
        self.ollama = ollama

    def _runtime(self) -> dict[str, Any]:
        runtime = get_runtime_settings()
        return {
            "history_turns": int(runtime.get("history_turns", 4)),
            "min_source_score": float(runtime.get("min_source_score", 0.0)),
            "citation_overlap": bool(runtime.get("citation_overlap", True)),
        }

    def prepare(
        self,
        question: str,
        history: list[dict[str, str]],
        sources: list[dict[str, Any]],
    ) -> dict[str, Any]:
        opts = self._runtime()
        refuse, message = should_refuse(sources, min_source_score=opts["min_source_score"])
        if refuse:
            return {
                "refuse": True,
                "answer": message,
                "messages": None,
                "citation": validate_citations(message, sources, require_overlap=False),
                "sources": sources,
                "intent": None,
                "context_stats": {"input": len(sources), "output": len(sources), "dropped": 0},
            }

        intent = detect_intent(question)
        pack = prepare_sources(sources)
        ordered = list(pack.get("sources") or [])
        messages = build_messages(
            question,
            history,
            ordered,
            history_turns=opts["history_turns"],
            intent=intent,
            prepared=pack,
        )
        if isinstance(messages, str):
            return {
                "refuse": True,
                "answer": messages,
                "messages": None,
                "citation": validate_citations(messages, ordered, require_overlap=False),
                "sources": ordered,
                "intent": intent.kind,
                "context_stats": pack.get("stats") or {},
            }
        return {
            "refuse": False,
            "answer": None,
            "messages": messages,
            "citation": None,
            "sources": ordered,
            "intent": intent.kind,
            "context_stats": pack.get("stats") or {},
        }

    def finalize(self, answer: str, sources: list[dict[str, Any]]) -> dict[str, Any]:
        opts = self._runtime()
        report = validate_citations(
            answer,
            sources,
            require_overlap=opts["citation_overlap"],
        )
        cleaned = strip_invalid_citations(answer, report["invalid_indices"])
        if cleaned != answer:
            report = validate_citations(
                cleaned,
                sources,
                require_overlap=opts["citation_overlap"],
            )
        return {"answer": cleaned, "citation": report}

    async def generate_stream(
        self,
        question: str,
        history: list[dict[str, str]],
        sources: list[dict[str, Any]],
    ) -> AsyncIterator[dict[str, Any]]:
        started = time.perf_counter()
        prepared = self.prepare(question, history, sources)
        gen_sources = list(prepared.get("sources") or sources)
        if prepared["refuse"]:
            text = str(prepared["answer"])
            yield {"type": "delta", "text": text}
            yield {
                "type": "meta",
                "refuse": True,
                "citation": prepared["citation"],
                "intent": prepared.get("intent"),
                "context_stats": prepared.get("context_stats"),
                "latency_ms": int((time.perf_counter() - started) * 1000),
            }
            return

        parts: list[str] = []
        stopped = False
        try:
            async for piece in self.ollama.chat_stream(prepared["messages"]):
                parts.append(piece)
                yield {"type": "delta", "text": piece}
        except (asyncio.CancelledError, GeneratorExit):
            stopped = True
            # Client disconnected / upstream aborted — keep partial text if any.
            if not parts:
                raise

        assembled = "".join(parts).strip()
        if not assembled:
            raise RuntimeError("聊天模型没有返回内容")
        final = self.finalize(assembled, gen_sources)
        yield {
            "type": "meta",
            "refuse": False,
            "answer": final["answer"],
            "citation": final["citation"],
            "intent": prepared.get("intent"),
            "context_stats": prepared.get("context_stats"),
            "stopped": stopped,
            "latency_ms": int((time.perf_counter() - started) * 1000),
        }
        logger.info(
            "generate done intent=%s grounded=%s cites=%s invalid=%s stopped=%s ctx=%s ms=%s",
            prepared.get("intent"),
            final["citation"].get("grounded"),
            final["citation"].get("cited_indices"),
            final["citation"].get("invalid_indices"),
            stopped,
            prepared.get("context_stats"),
            int((time.perf_counter() - started) * 1000),
        )

    async def generate(
        self,
        question: str,
        history: list[dict[str, str]],
        sources: list[dict[str, Any]],
    ) -> dict[str, Any]:
        answer_parts: list[str] = []
        meta: dict[str, Any] | None = None
        async for event in self.generate_stream(question, history, sources):
            if event.get("type") == "delta":
                answer_parts.append(str(event.get("text") or ""))
            elif event.get("type") == "meta":
                meta = event
        streamed = "".join(answer_parts).strip()
        answer = str((meta or {}).get("answer") or streamed)
        # Recompute prepared sources for response payload consistency with citations.
        pack = prepare_sources(sources) if sources else {"sources": []}
        prepared_sources = list(pack.get("sources") or sources)
        citation = (meta or {}).get("citation") or validate_citations(answer, prepared_sources)
        return {
            "answer": answer,
            "refuse": bool((meta or {}).get("refuse")),
            "citation": citation,
            "latency_ms": (meta or {}).get("latency_ms"),
            "intent": (meta or {}).get("intent"),
            "context_stats": (meta or {}).get("context_stats"),
            "sources": prepared_sources,
        }
