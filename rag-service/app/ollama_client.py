import json
import re

import httpx

from app.config import settings
from app.runtime_settings import get_runtime_settings

THINK = re.compile(r"<think>[\s\S]*?</think>", re.IGNORECASE)
ENDINGS = tuple("。！？.!?…」』）)")


class OllamaClient:
    def __init__(self) -> None:
        self._client = httpx.AsyncClient(
            base_url=settings.ollama_base_url,
            timeout=httpx.Timeout(connect=30.0, read=600.0, write=60.0, pool=30.0),
        )

    async def close(self) -> None:
        await self._client.aclose()

    async def list_models(self) -> list[dict]:
        response = await self._client.get("/api/tags")
        response.raise_for_status()
        models = response.json().get("models") or []
        items = []
        for model in models:
            name = str(model.get("name") or "")
            if not name:
                continue
            items.append(
                {
                    "name": name,
                    "size": model.get("size"),
                    "modified_at": model.get("modified_at"),
                    "digest": model.get("digest"),
                }
            )
        return items

    async def embed(self, texts: list[str]) -> list[list[float]]:
        runtime = get_runtime_settings()
        response = await self._client.post(
            "/api/embed",
            json={"model": runtime["embed_model"], "input": texts, "keep_alive": 0},
        )
        response.raise_for_status()
        embeddings = response.json().get("embeddings")
        if not isinstance(embeddings, list) or len(embeddings) != len(texts):
            raise RuntimeError("Ollama 没有返回对应数量的向量")
        return embeddings

    def _chat_payload(self, messages: list[dict[str, str]], stream: bool) -> dict:
        runtime = get_runtime_settings()
        return {
            "model": str(runtime.get("chat_model") or settings.ollama_chat_model),
            "messages": messages,
            "stream": stream,
            "think": False,
            "keep_alive": runtime["keep_alive"],
            "options": {
                "temperature": runtime["temperature"],
                "num_ctx": runtime["num_ctx"],
                "num_predict": runtime["num_predict"],
                "num_thread": runtime["num_thread"],
            },
        }

    @staticmethod
    def looks_incomplete(text: str) -> bool:
        cleaned = THINK.sub("", text).strip()
        if not cleaned:
            return True
        if cleaned.endswith(ENDINGS):
            return False
        if cleaned[-1] in "，、,;；:：-—（(《<\"":
            return True
        dangling = ("例如", "包括", "如下", "以及", "或者", "并且", "首先", "其次", "最后", "是", "为", "和", "与", "及")
        return any(cleaned.endswith(item) for item in dangling)

    async def chat_stream_once(self, messages: list[dict[str, str]]):
        truncated = False
        async with self._client.stream("POST", "/api/chat", json=self._chat_payload(messages, True)) as response:
            response.raise_for_status()
            async for line in response.aiter_lines():
                if not line.strip():
                    continue
                payload = json.loads(line)
                message = payload.get("message") or {}
                piece = THINK.sub("", str(message.get("content") or ""))
                if piece:
                    yield piece, False
                if payload.get("done"):
                    truncated = payload.get("done_reason") == "length"
        if truncated:
            yield "", True

    async def chat_stream(self, messages: list[dict[str, str]]):
        """Stream a full answer; auto-continue up to 2 times if cut off."""
        working = list(messages)
        assembled = ""
        for round_index in range(3):
            truncated = False
            chunk = ""
            async for piece, hit_limit in self.chat_stream_once(working):
                if hit_limit:
                    truncated = True
                    continue
                if piece:
                    chunk += piece
                    assembled += piece
                    yield piece
            if not truncated and not self.looks_incomplete(assembled):
                return
            if round_index >= 2:
                return
            # continue from where it stopped
            working = list(messages) + [
                {"role": "assistant", "content": assembled},
                {
                    "role": "user",
                    "content": "上一段还没写完。请紧接着继续写完，不要重复已经写过的句子，写到完整结论为止。",
                },
            ]

    async def chat(self, messages: list[dict[str, str]], model: str | None = None) -> str:
        parts: list[str] = []
        async for piece in self.chat_stream(messages):
            parts.append(piece)
        content = THINK.sub("", "".join(parts)).strip()
        if not content:
            raise RuntimeError("聊天模型没有返回内容")
        return content
