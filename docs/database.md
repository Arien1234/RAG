# Database

## PostgreSQL (business)

Owned primarily by NestJS/TypeORM. FastAPI opens a read/ping connection for health checks via SQLAlchemy (`postgresql+psycopg://…`).

Tables: `users`, `knowledge_bases`, `documents`, `conversations`, `messages`.

## Redis

| DB index | Use |
| --- | --- |
| `0` (`REDIS_DB`) | Document job status keys `rag:doc:{id}` |
| `1` (`CELERY_REDIS_DB`) | Celery broker + result backend |

## Qdrant

Collection `rag_chunks` — dense vectors + payload filters (`tenant_id`, `kb_id`, `document_id`). Optional sparse named vector; BM25 runs in-process at query time.
