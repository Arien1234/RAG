from pathlib import Path

from pydantic_settings import BaseSettings, SettingsConfigDict


def repo_root() -> Path:
    return Path(__file__).resolve().parents[2]


def storage_dir(env_value: str, folder: str) -> Path:
    if not env_value or env_value.startswith("/app") or env_value.startswith("\\app"):
        path = repo_root() / "storage" / folder
    else:
        path = Path(env_value)
    path.mkdir(parents=True, exist_ok=True)
    return path


class Settings(BaseSettings):
    model_config = SettingsConfigDict(
        env_file=repo_root() / ".env",
        env_file_encoding="utf-8",
        extra="ignore",
    )

    app_env: str = "development"
    qdrant_url: str = "http://127.0.0.1:6333"
    qdrant_api_key: str = ""
    qdrant_collection: str = "rag_chunks"
    redis_password: str = ""
    ollama_embed_model: str = "bge-m3"
    ollama_chat_model: str = "qwen2.5:3b"
    upload_dir: str = ""
    processed_dir: str = ""
    chunk_size: int = 700
    chunk_overlap: int = 100
    retrieval_top_k: int = 10
    rerank_top_k: int = 5
    vector_size: int = 1024
    internal_token: str = ""
    max_chunks: int = 80

    @property
    def ollama_base_url(self) -> str:
        return "http://127.0.0.1:11434"

    @property
    def redis_url(self) -> str:
        if not self.redis_password:
            return "redis://127.0.0.1:6379/0"
        return f"redis://:{self.redis_password}@127.0.0.1:6379/0"

    @property
    def uploads(self) -> Path:
        return storage_dir(self.upload_dir, "uploads")

    @property
    def processed(self) -> Path:
        return storage_dir(self.processed_dir, "processed")


settings = Settings()
