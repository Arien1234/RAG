# Indexing & Retrieval

入库后子块经 Embedding 写入 Qdrant；问答时走混合检索再交给生成。

## Index layer

### EmbeddingProvider

- `embed_documents` / `embed_query` / `get_dimension` / `get_model_name` / `get_index_version`
- Default: Ollama `bge-m3` dense (1024-d)
- Optional lexical sparse for Qdrant named vector `sparse`

### Version / dedup APIs

- `GET /v1/index/meta`
- `POST /v1/index/check-duplicate`
- `POST /v1/documents/{id}/reindex`
- `GET /v1/documents/{id}/reembed-needed`

## Hybrid retrieval

```text
question
  → Dense recall (Qdrant)
  → Sparse recall (if collection ready)
  → BM25 re-rank pool (in-memory BM25)
  → RRF fusion (k=60)
  → near-duplicate drop
  → Reranker (optional BGE; default noop)
  → Parent-Child expand
  → sources (+ debug ranks/scores)
```

### Why RRF

Do not add raw dense/BM25 scores. RRF uses ranks: `1/(k + rank)` per channel, then sums.

Each source keeps:

- `retrieval.sources` — which channels contributed
- `retrieval.ranks` — original ranks
- `retrieval.scores` — channel scores + RRF parts
- `fused_score` / `rerank_score`

### Metadata filters

`POST /v1/retrieve` accepts optional `document_id` (and pipeline accepts a filters dict for `kind` / `index_version` / …).

### Reranker

- `RERANKER_ENABLED=false` by default (CPU host)
- When enabled: FlagEmbedding or sentence-transformers CrossEncoder
- Timeout / load failure → noop pass-through of RRF order

### Parent expand

Child hits with `parent_id` load parent text from `storage/processed/{document_id}.json` for richer context while citation stays on the child chunk.
