import httpx

from app.config import settings


class OllamaClient:
    def __init__(self) -> None:
        self._client = httpx.AsyncClient(base_url=settings.ollama_base_url, timeout=httpx.Timeout(180))

    async def close(self) -> None:
        await self._client.aclose()

    async def embed(self, texts: list[str]) -> list[list[float]]:
        response = await self._client.post(
            "/api/embed",
            json={"model": settings.ollama_embed_model, "input": texts, "keep_alive": 0},
        )
        response.raise_for_status()
        embeddings = response.json().get("embeddings")
        if not isinstance(embeddings, list) or len(embeddings) != len(texts):
            raise RuntimeError("Ollama 没有返回对应数量的向量")
        return embeddings

    async def chat(self, messages: list[dict[str, str]]) -> str:
        response = await self._client.post(
            "/api/chat",
            json={
                "model": settings.ollama_chat_model,
                "messages": messages,
                "stream": False,
                "keep_alive": "2m",
                "options": {"temperature": 0.2, "num_ctx": 4096},
            },
        )
        response.raise_for_status()
        content = response.json().get("message", {}).get("content", "")
        if not isinstance(content, str) or not content.strip():
            raise RuntimeError("聊天模型没有返回内容")
        return content.strip()
