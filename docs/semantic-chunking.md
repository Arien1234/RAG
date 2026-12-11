# 语义切分（Semantic Chunking）

在**结构感知分组之后**，对过长的 `paragraph` / 连续叙述 `list` 启用 BGE-M3 相邻句距离切分；表格、代码仍走原策略。短文本不额外算句向量。

算法思想对齐 LangChain 实验性 SemanticChunker（百分位 / 标准差 / 四分位距断点），实现为项目内自研模块（`app/chunking/semantic/`），复用现有 Ollama `bge-m3`，**不安装** LangChain / PyTorch 等额外重型依赖。

## 插入位置

```text
解析 → Element / section_path
  → structure_aware_children 分组（标题/页边界；table/code 分流）
  → records_from_group
       ├─ 未达阈值 → text_pack / token 切分（超长优先递归字符再校验 token）
       └─ 达阈值 → SentenceSplitter（中英标点）
                 → 句窗口 Embedding（批量 + 缓存，复用 BGE-M3）
                 → 余弦距离 + 可配置断点策略
                 → 短块合并 → 超长 recursive 字符兜底
                 → 失败则回退 text_pack
  → Parent-Child → 最终 Chunk Embedding → Qdrant
```

句向量**只用于找边界**，不写入 Qdrant。最终入库向量仍按 chunk `content` 再算一遍。

## 配置（`.env`）

| 变量 | 默认 | 含义 |
| --- | --- | --- |
| `SEMANTIC_CHUNKING_ENABLED` | true | 总开关 |
| `SEMANTIC_MIN_TEXT_LENGTH` | 700 | 触发最小字符数 |
| `SEMANTIC_MIN_SENTENCES` | 4 | 触发最少句子数 |
| `SEMANTIC_BUFFER_SIZE` | 1 | 句窗口半径 |
| `SEMANTIC_BREAKPOINT_METHOD` | percentile | `percentile` / `standard_deviation` / `interquartile` |
| `SEMANTIC_BREAKPOINT_PERCENTILE` | 95 | 百分位阈值（**0–100 刻度**；不是余弦相似度 0.95） |
| `SEMANTIC_BREAKPOINT_STD_AMOUNT` | 3 | `standard_deviation`：mean + amount × std |
| `SEMANTIC_BREAKPOINT_IQR_AMOUNT` | 1.5 | `interquartile`：mean + amount × IQR |
| `SEMANTIC_MIN_CHUNK_LENGTH` | 200 | 过短合并阈值 |
| `SEMANTIC_MAX_CHUNK_LENGTH` | 700 | 超长进递归兜底（字符预算） |
| `SEMANTIC_OVERLAP` | 0 | 语义块默认不重叠 |
| `SEMANTIC_RECURSIVE_OVERLAP` | 100 | 递归字符重叠 |
| `SEMANTIC_EMBED_BATCH_SIZE` | 8 | 句向量批大小 |

结构路径默认 token 预算仍为 `CHUNK_SIZE=900`、`CHUNK_OVERLAP=120`，与语义字符上限相互独立。

### 递归分隔符优先级

借鉴 `RecursiveCharacterTextSplitter`，项目内实现于 `app/chunking/semantic/recursive.py`：

`\n\n` → `\n` → `。！？ . ! ?` → `； ;` → `， ,` → 空格 → 字符硬切。

## 元数据

每个可检索 Chunk 继续带有业务字段：`document_id`（入库时）、`section` / `heading_path`、`page_number`、`kind`（content_type）、`chunk_id` / 索引序、来源与 Parent 关系等。

`metadata` 额外可含：

| 字段 | 含义 |
| --- | --- |
| `chunking_method` | `structural` / `semantic` / `recursive` / `table` / `code` |
| `semantic_group_id` | 语义分组 ID |
| `semantic_boundary_score` | 断点处余弦距离（有断点时） |
| `sentence_start` / `sentence_end` | 句索引范围 |
| `start_char` / `end_char` | 原文字符跨度 |
| `heading_path` | 完整标题路径（与顶层字段一致，便于预览 JSON） |

顶层 `ChunkRecord` 仍含 `heading_path`、`section`、`page_number`、`body`、`parent_id` 等，保证 Qdrant payload 与 `storage/processed/{id}.json` 兼容。

## 命令

```powershell
cd D:\web-rag\rag-service
.\.venv\Scripts\python -m pytest tests\chunking -q
.\.venv\Scripts\python scripts\ab_semantic_chunking.py
.\.venv\Scripts\python scripts\ab_semantic_chunking.py --live
.\.venv\Scripts\python scripts\ab_semantic_chunking.py --formats md,txt,html,pdf,docx,xlsx,pptx
```

A/B/C 说明见脚本输出：`A` 结构-only、`B` 递归结构路径、`C` 结构+语义。短样例通常不触发语义；长正文或 `--live`（本机 `bge-m3`）更能看出差异。检索指标（Recall@5 / MRR@5 等）见 `docs/evaluation.md`。
