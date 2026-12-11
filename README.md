# 知页（web-rag）

本地多知识库 RAG：用户在网页上传资料、提问；系统先把资料切成可检索的块并建索引，再按问题检索相关块，最后用本地大模型只根据这些资料生成回答。

---

## 1. 系统怎么跑起来

三层应用 + 三类基础设施 + 本地模型。职责拆开，避免「业务库」和「向量检索」搅在一起。

```text
浏览器
  └─ Vue 3 (:5173)                 界面：登录 / 知识库 / 上传 / 问答 / 配置
        │  JWT
        └─ NestJS (:3100)          业务：账号权限、文件落盘、对话落库、编排 AI
              │  X-Internal-Token
              └─ FastAPI (:8010)   AI：解析、切分、索引、检索、生成
                    ├─ Celery + Redis     入库任务异步执行、任务状态
                    ├─ PostgreSQL         用户 / 知识库 / 文档元数据 / 对话
                    ├─ Qdrant             chunk 向量与过滤字段
                    └─ Ollama             Embedding / 聊天 / 可选看图
```

| 技术 | 在流程里干什么 |
| --- | --- |
| **Vue 3 + Vite + Vue Router + Pinia + Element Plus** | 前端；Pinia 保住问答流式生成，切页不中断 |
| **NestJS + TypeORM + JWT** | 业务 API；鉴权、权限、上传、会话持久化；对外只暴露 Nest |
| **FastAPI + httpx** | AI HTTP 服务；不直接对浏览器，只信 Nest 的内部 Token |
| **Celery（Windows 用 solo）+ Redis** | 解析/切分/嵌入耗时长，入队异步跑；Redis 兼 broker 与文档任务状态 |
| **PostgreSQL** | 结构化业务数据（谁、哪个库、哪份文档、哪段对话）；Nest 主读写，FastAPI 可健康检查 |
| **Qdrant** | 向量库；按知识库/文档过滤后召回 chunk |
| **Ollama** | 本机模型网关：`bge-m3` 向量、`qwen3.5:9b` 回答、可选 `qwen2.5vl:7b` 看图 |
| **自研切分 / 检索流水线** | 结构感知 + 递归字符切分 + 可选 BGE-M3 语义断点；HybridRetriever（Dense + 内存 BM25 + RRF）；**未使用** LangChain / LlamaIndex |
| **Docker Compose** | 只起 Postgres / Redis / Qdrant；应用与 Ollama 跑在本机，方便连本地模型 |

可选（默认关）：Docling 混合切分；BGE CrossEncoder 重排（需自行安装 FlagEmbedding / sentence-transformers，未写入基础 `requirements.txt`）。

鉴权绑定：

- 浏览器 → Nest：`Authorization: Bearer <JWT>`
- Nest → FastAPI：`X-Internal-Token`（与 `.env` 中 `INTERNAL_TOKEN` 一致）
- FastAPI 不信任浏览器直连业务操作

---

## 2. 入库全流程（资料如何变成可检索索引）

目标：一份文件/网页 → 结构化文本 → 切块 → 向量 → Qdrant；业务侧在 Postgres 里跟踪状态。

```text
用户上传 / 粘贴 URL
  → Nest 落盘（或记 URL）+ Postgres 建 document（pending）
  → Nest 调 FastAPI /v1/ingest*
  → FastAPI 入队 Celery（Redis）
  → Worker 执行：
       解析 →（可选）图片转文字 → 切分 → Embedding → 写入 Qdrant
  → Redis / Postgres 更新状态（ready / failed）
```

### 逐步：技术 × 用途

| 步骤 | 技术 | 用途 |
| --- | --- | --- |
| 1. 上传与元数据 | Nest + 本地 `storage/` + Postgres `documents` | 原件落盘；记录租户、知识库、文件名、状态 |
| 2. 触发入库 | Nest `RagClient` → FastAPI `/v1/ingest` | 业务层不跑 AI；只发内部请求 |
| 3. 异步调度 | Celery + Redis（`RAG_TASK_BACKEND=celery`） | 避免 HTTP 超时；Worker 串行处理大文件（solo） |
| 4. 解析 | 按后缀选解析器：PyMuPDF / Word / Excel / PPT / MD·TXT·CSV / Trafilatura（网页） | 统一成 `Document` + `Element`（标题、段落、表格、代码…）；失败标 `failed`，不静默丢内容 |
| 5. 图片（可选） | Ollama 视觉模型（默认 `qwen2.5vl:7b`） | 有模型：抽图 → 转成「【图片转写】…」再切分；**无模型则跳过**，设置页提示 |
| 6. 切分 | 结构分组 →（长正文）BGE-M3 语义断点 → 递归字符兜底 → Parent-Child | 默认 `CHUNK_SIZE=900` / `CHUNK_OVERLAP=120`；表格/代码不进语义切分；断点策略默认 percentile（另有 std / IQR）；句向量只找边界，不入库 |
| 7. 向量化 | Ollama `bge-m3`（EmbeddingProvider） | **最终 Chunk** → dense 向量；可选 sparse 命名向量 |
| 8. 索引写入 | Qdrant collection `rag_chunks` | 向量 + payload（`tenant_id` / `kb_id` / `document_id` / chunk 元数据） |
| 9. 预览与质检 | `storage/processed/{document_id}.json` | 切分结果可复查；Parent 扩展时读父块正文 |

切分见 `docs/chunking.md`、`docs/semantic-chunking.md`；解析与看图见 `docs/document-parsing.md`。

---

## 3. 问答全流程（问题如何变成回答）

目标：只根据本知识库检索到的资料生成答案；无可靠资料则拒答。前端只展示回答正文（不展示引用卡片）。

```text
用户提问（可带多轮历史）
  → Vue（Pinia 流式状态）→ Nest（JWT + 写 messages）
  → FastAPI /v1/chat（或 retrieve + generate/stream）
       → HybridRetriever：Dense + BM25（+ 可选 Sparse）→ RRF → 去重 → 可选 Rerank → Parent 扩展
       → GenerationPipeline：拒答门 → Prompt → Ollama 流式生成 → 服务端引用校验
  → Nest 落库 → 前端只渲染回答文本
```

### 逐步：技术 × 用途

| 步骤 | 技术 | 用途 |
| --- | --- | --- |
| 1. 提问与会话 | Vue Pinia + Nest + Postgres `conversations` / `messages` | 切页不停流；对话可追溯 |
| 2. 编排 | Nest `RagClient` → FastAPI | 统一鉴权与落库；AI 细节关在 FastAPI |
| 3. Dense 召回 | Qdrant + Ollama `bge-m3` | 语义相近的 chunk |
| 4. 词法召回 | 内存 BM25（+ 可选 Qdrant Sparse） | 补专有名词、编号、表格关键词 |
| 5. 融合 | RRF（`1/(k+rank)`，k=60） | **不**直接加原始分数；按排名融合多路结果 |
| 6. 去重 / 重排 | near-dup 过滤；可选 BGE CrossEncoder（默认关，省 CPU） | 去掉近似重复；需要时再精排 |
| 7. 上下文扩展 | Parent-Child：命中子块 → 读父块文本 | 检索准、回答上下文够 |
| 8. 拒答 | `MIN_SOURCE_SCORE` / 无来源门控 | 没有可用资料时不调 LLM，直接拒答 |
| 9. 上下文整理 | 近重复去重 + 按章节主题归组 + 规则意图识别 | 一次 LLM 调用内完成理解与成文，不另开模型 |
| 10. 生成 | Ollama `qwen3.5:9b` + 重组式 System Prompt | 通顺中文、证据约束；服务端校验 `[n]` |
| 11. 展示 | 前端去掉引用 UI | 产品上只看答案 |

检索见 `docs/retrieval.md`；生成与引用见 `docs/generation.md`。

---

## 4. 数据落在哪

| 存哪 | 存什么 | 谁读写 |
| --- | --- | --- |
| **PostgreSQL** | 用户、角色、知识库、文档元数据、对话消息 | Nest（主）；FastAPI 可健康检查 |
| **Qdrant** | chunk 向量 + 过滤 payload | FastAPI / Worker |
| **Redis DB0** | 文档任务状态 `rag:doc:{id}` | FastAPI / Worker |
| **Redis DB1** | Celery broker / result | Celery |
| **`storage/`** | 上传原件、切分预览 JSON、运行时 settings | Nest 写原件；AI 读写处理产物 |

---

## 5. 启动

前置：Docker、pnpm、`rag-service/.venv`、Ollama（至少 `bge-m3`、`qwen3.5:9b`）。

```powershell
cd D:\web-rag
pnpm infra:up    # Postgres / Redis / Qdrant
pnpm dev         # 前端 + Nest + FastAPI（另开 Worker：pnpm dev:worker）
```

| 服务 | 地址 |
| --- | --- |
| 前端 | http://127.0.0.1:5173 |
| Nest | http://127.0.0.1:3100 |
| FastAPI | http://127.0.0.1:8010 |

账号见 `.env` 的 `ADMIN_*`。无 Celery Worker 时文档会停在 `pending`。  
`pnpm dev` 会先检查 5173 / 3100 / 8010；若端口已被占用会直接拒绝启动，避免半套进程互相抢端口。

| 配置 | 作用 |
| --- | --- |
| `REDIS_HOST=127.0.0.1` | 本机连 Redis（不要用容器主机名 `redis`） |
| `RAG_TASK_BACKEND` | `celery`（默认）/ `asyncio`（调试） |
| `CHUNK_STRATEGY` / `PARENT_CHILD_ENABLED` | 切分策略（默认 structure + 父子块） |
| `CHUNK_SIZE` / `CHUNK_OVERLAP` | 子块 token 预算（默认 900 / 120） |
| `SEMANTIC_CHUNKING_ENABLED` 等 `SEMANTIC_*` | 语义切分；含 `BREAKPOINT_METHOD=percentile\|standard_deviation\|interquartile`（见 `docs/semantic-chunking.md`） |
| `VISION_CAPTION_ENABLED` / `OLLAMA_VISION_MODEL` | 图片转文字（无模型自动跳过） |
| `RERANKER_ENABLED` | 重排（默认关） |
| `MAX_CHUNKS` | 单文档可检索片段上限（默认 80；超出明确提示） |

测试：`pnpm test:rag`。切分对比：`rag-service/scripts/ab_semantic_chunking.py`。部署细节：`docs/deployment.md`。

---

## 6. 文档索引

| 文档 | 内容 |
| --- | --- |
| `docs/architecture.md` | 运行拓扑摘要（指向本文完整设计） |
| `docs/database.md` | Postgres / Redis / Qdrant |
| `docs/document-parsing.md` | 解析与图片转写 |
| `docs/chunking.md` | 结构感知切分与 Parent-Child |
| `docs/semantic-chunking.md` | BGE-M3 语义断点与递归兜底 |
| `docs/retrieval.md` | 混合检索 |
| `docs/generation.md` | 生成与引用校验 |
| `docs/evaluation.md` | 评估集与检索/生成指标 |
| `docs/deployment.md` | 部署与启动顺序 |
| `docs/acceptance.md` | 验收清单 |
