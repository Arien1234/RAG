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
    log_level: str = "INFO"

    postgres_host: str = "127.0.0.1"
    postgres_port: int = 5432
    postgres_db: str = "rag_db"
    postgres_user: str = "rag_user"
    postgres_password: str = ""

    qdrant_url: str = "http://127.0.0.1:6333"
    qdrant_api_key: str = ""
    qdrant_collection: str = "rag_chunks"
    # Empty dense_vector_name keeps compatibility with the existing unnamed dense collection.
    dense_vector_name: str = ""
    sparse_vector_name: str = "sparse"
    sparse_enabled: bool = True
    embedding_provider: str = "bge-m3"
    index_version: str = "4"

    redis_host: str = "127.0.0.1"
    redis_port: int = 6379
    redis_password: str = ""
    redis_db: int = 0
    celery_redis_db: int = 1

    ollama_embed_model: str = "bge-m3"
    ollama_chat_model: str = "qwen3.5:9b"
    upload_dir: str = ""
    processed_dir: str = ""
    chunk_size: int = 900
    chunk_overlap: int = 120
    retrieval_top_k: int = 10
    rerank_top_k: int = 5
    vector_size: int = 1024
    internal_token: str = ""
    max_chunks: int = 80

    # celery | asyncio — asyncio is a local fallback when no worker is running
    rag_task_backend: str = "celery"
    celery_task_always_eager: bool = False

    # Docling is optional and heavy on CPU-only hosts; keep off unless explicitly enabled.
    docling_enabled: bool = False
    # structure | hybrid (Docling HybridChunker when available)
    chunk_strategy: str = "structure"
    parent_child_enabled: bool = True

    # Semantic chunking (adaptive, BGE-M3 adjacent-sentence distances)
    semantic_chunking_enabled: bool = True
    semantic_min_text_length: int = 700
    semantic_min_sentences: int = 4
    semantic_buffer_size: int = 1
    semantic_breakpoint_method: str = "percentile"
    # Percentile uses 0–100 scale (95 ≠ cosine similarity 0.95).
    semantic_breakpoint_percentile: float = 95.0
    # Used when method=standard_deviation (mean + amount * std).
    semantic_breakpoint_std_amount: float = 3.0
    # Used when method=interquartile (mean + amount * IQR).
    semantic_breakpoint_iqr_amount: float = 1.5
    semantic_min_chunk_length: int = 200
    semantic_max_chunk_length: int = 700
    semantic_overlap: int = 0
    semantic_recursive_overlap: int = 100
    semantic_embed_batch_size: int = 8

    # Retrieval / rerank
    rrf_k: int = 60
    reranker_enabled: bool = False
    reranker_model: str = "BAAI/bge-reranker-v2-m3"
    reranker_device: str = "cpu"
    reranker_timeout_seconds: float = 20.0

    # Generation
    history_turns: int = 4
    min_source_score: float = 0.0
    citation_overlap: bool = True

    # Vision caption (image → text via Qwen-VL before chunking)
    vision_caption_enabled: bool = True
    ollama_vision_model: str = "qwen2.5vl:7b"
    vision_max_images_per_doc: int = 16
    vision_min_image_side: int = 64
    vision_timeout_seconds: float = 120.0
    vision_num_predict: int = 512

    @property
    def ollama_base_url(self) -> str:
        return "http://127.0.0.1:11434"

    @property
    def redis_url(self) -> str:
        auth = f":{self.redis_password}@" if self.redis_password else ""
        return f"redis://{auth}{self.redis_host}:{self.redis_port}/{self.redis_db}"

    @property
    def celery_broker_url(self) -> str:
        auth = f":{self.redis_password}@" if self.redis_password else ""
        return f"redis://{auth}{self.redis_host}:{self.redis_port}/{self.celery_redis_db}"

    @property
    def celery_result_url(self) -> str:
        return self.celery_broker_url

    @property
    def postgres_url(self) -> str:
        return (
            f"postgresql+psycopg://{self.postgres_user}:{self.postgres_password}"
            f"@{self.postgres_host}:{self.postgres_port}/{self.postgres_db}"
        )

    @property
    def uploads(self) -> Path:
        return storage_dir(self.upload_dir, "uploads")

    @property
    def processed(self) -> Path:
        return storage_dir(self.processed_dir, "processed")


settings = Settings()
