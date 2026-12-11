# Architecture

完整「运行流程 × 技术用途」设计见仓库根目录 [`README.md`](../README.md)。

本目录按主题补细节：

| 文档 | 内容 |
| --- | --- |
| `database.md` | Postgres / Redis / Qdrant |
| `document-parsing.md` | 解析与 Document 模型 |
| `chunking.md` | 结构感知切分、递归兜底、Parent-Child |
| `semantic-chunking.md` | BGE-M3 语义断点（percentile / std / IQR；自研，非 LangChain 依赖） |
| `retrieval.md` | 索引与混合检索（Dense + 内存 BM25 + RRF） |
| `generation.md` | Prompt 与引用 |
| `evaluation.md` | 评估集与指标（Recall / MRR / Hit 等） |
| `deployment.md` | 部署 |
| `acceptance.md` | 验收清单 |

## 运行拓扑

```text
Vue (:5173) ──JWT──► NestJS (:3100) ──X-Internal-Token──► FastAPI (:8010)
                         │                                    │
                         ▼                                    ├─ Celery worker（入库）
                    PostgreSQL                                ├─ Redis（任务状态 + Celery）
                                                              ├─ Qdrant（向量）
                                                              └─ Ollama（向量 / 聊天 / 可选看图）
```

- **入库**：Nest 落盘并建 document → FastAPI 入队 → Worker 解析/切分/嵌入 → Qdrant；状态写 Redis / Postgres。
- **问答**：Nest 落对话 → FastAPI 混合检索 + 生成；前端只展示回答正文。
- **调试**：可设 `RAG_TASK_BACKEND=asyncio`，入库不经 Celery Worker（仅本机调试）。
