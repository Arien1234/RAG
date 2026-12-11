# Evaluation

## Goals

- Keep a **versioned annotated set** (not ad-hoc chat checks).
- Report **retrieval** and **generation** metrics that can be reproduced offline.
- Compare strategies with numbers; never claim a global “best” outside the report scope.

## Dataset format

JSON object:

```json
{
  "name": "web-rag-sample",
  "version": "1",
  "cases": [
    {
      "id": "q-single-fact",
      "category": "single_fact",
      "question": "...",
      "gold_chunk_ids": ["..."],
      "gold_document_ids": ["..."],
      "gold_answer": "...",
      "expect_refuse": false,
      "history": [],
      "predicted_chunk_ids": ["..."],
      "predicted_contexts": ["..."],
      "predicted_answer": "....[1]"
    }
  ]
}
```

Required categories (sample covers all):

`single_fact` · `cross_section` · `cross_document` · `keyword_exact` · `table_query` · `numeric_query` · `long_document` · `no_answer` · `ambiguous` · `multi_turn`

Builtin sample: `rag-service/evaluation/datasets/sample_v1.json`.

## Metrics

### Retrieval

- Recall@K / Precision@K / MRR / nDCG@K
- Empty gold (unanswerable): score `1.0` only when prediction is also empty

### Generation (heuristic, no RAGAS required)

- Faithfulness — answer tokens covered by contexts
- Answer Relevancy — overlap with question
- Context Precision / Context Recall — vs gold ids
- Citation Accuracy — server `[n]` validation
- Refuse Accuracy — when `expect_refuse=true`

Optional later: plug RAGAS LLM judges behind the same report schema.

## Modes

| mode | meaning |
|---|---|
| `offline` | Score recorded predictions in the dataset (CI-friendly) |
| `live` | Call `HybridRetriever` (+ optional generator) against a real KB |

Offline compare still varies `rerank_top_k` truncation so Top-K differences are visible without Qdrant.

## APIs

- `POST /v1/evaluation/run`
- `POST /v1/evaluation/compare`

Reports land in `storage/evaluation/*.json` + `*.md`.

## CLI

```powershell
cd D:\web-rag
.\rag-service\.venv\Scripts\python.exe scripts\eval_rag.py --dataset sample_v1.json --mode offline --compare
```

## Strategy compare disclaimer

Winner is **only** relative to the current dataset + strategy list + primary metric. Do not advertise it as a universal optimum.
