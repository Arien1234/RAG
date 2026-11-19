# 知页 · RAG Knowledge Base

本机可运行、同一套配置可迁到 Linux 服务器的多用户 RAG 知识库。支持登录、建知识库、上传文件、采集公开网页、结构感知切分、重新切分，以及基于本地模型的权威问答。

产品界面品牌为「知页」。前端从不直接调用 FastAPI，统一经 NestJS。

## 开始使用

基础设施先启动。三个应用跑在 Windows 上，不放进容器，以便直接调用本机 Ollama。

```powershell
cd D:\web-rag
pnpm infra:up
pnpm dev
```

打开 <http://localhost:5173>。初始账号 `admin`，密码 `Admin@2026`。

| 进程 | 地址 |
| --- | --- |
| Vue（Vite） | http://localhost:5173 |
| NestJS | http://127.0.0.1:3100 |
| FastAPI | http://127.0.0.1:8010 |

本机 3000 端口已被 Dokploy 占用，业务 API 使用 3100。Vite 把 `/api` 代理到 Nest。也可分开启动：`pnpm dev:rag`、`pnpm dev:backend`、`pnpm dev:frontend`。

上传或采集后，状态会从「解析中」变成「已完成」或「失败」。只有已完成的片段参与问答。知识库详情可载入示例 `rag-intro.md`，也可对已有资料点「重新切分」或「全部重新切分」。

## 当前进度

| 阶段 | 内容 | 状态 |
| --- | --- | --- |
| 01 | Docker 基础设施、环境变量、本机模型 | 已完成 |
| 02 | FastAPI：切片、向量化、检索、问答 | 已完成 |
| 03 | PDF、Word、TXT、Markdown、Excel、PPT、HTML、网页入库 | 已完成 |
| 04 | 结构识别 + 标题感知切分；查看切分；重新切分 | 已完成 |
| 05 | 网页：正文提取、DOM 切分、内容哈希、SSRF 限制 | 已完成 |
| 06 | 混合检索（向量 + 关键词）与服务端租户过滤 | 已完成 |
| 07 | NestJS：登录、知识库、文件、网页、对话 | 已完成 |
| 08 | Vue 3：总览、知识库、上传/采集、切分预览、问答 | 已完成 |
| 09 | 组织、成员和更完整的任务日志 | 未做 |
| 10 | Linux 服务器反向代理与 HTTPS | 未做 |
| 11 | 整站采集、定时重抓、PPT/PDF 图片 OCR | 未做 |

当前租户就是登录用户 ID。检索条件同时带上 `tenant_id` 和 `kb_id`。组织、成员表尚未建立。

## 技术栈

| 模块 | 技术 | 职责 |
| --- | --- | --- |
| 前端 | Vue 3 + Vite + TypeScript + Element Plus | 总览、知识库、切分预览、问答 |
| 业务后端 | NestJS + TypeORM | 用户、JWT、知识库、文件元数据、对话、内部调用 RAG |
| RAG 服务 | Python + FastAPI | 解析、结构切分、Embedding、检索、生成 |
| 向量库 | Qdrant 1.20.2 | 向量与片段 payload |
| 业务库 | PostgreSQL 16 | 用户、知识库、文档、对话、消息 |
| 任务状态 | Redis 7 | `rag:doc:{documentId}`，约 7 天 |
| 模型 | 本机 Ollama | `bge-m3`（1024 维）向量；`qwen2.5:3b` 回答 |
| 文件存储 | `storage/uploads`、`storage/processed` | 原文件与切分预览 |
| 部署 | Docker Compose | 只跑 Postgres / Qdrant / Redis |

NestJS 管产品和权限，FastAPI 管文档与模型。两边用内部 HTTP，请求头 `X-Internal-Token`。前端只访问 Nest 的 `/api`。

## 架构

```text
浏览器
  |  HTTP（Vite 代理 /api）
Vue 3
  |  JWT
NestJS  ── PostgreSQL（用户、知识库、文档、对话）
  |  内部 HTTP + X-Internal-Token
FastAPI
  |-- Qdrant       向量与片段
  |-- Redis        文档处理状态
  |-- storage/     上传文件与切分结果
  +-- Ollama       Embedding / 聊天
```

检索必须由服务端带上调用者有权访问的 `tenant_id` 和 `kb_id`，不能只相信前端传来的知识库 ID。Qdrant 用 payload 过滤实现，见 [Qdrant filtering](https://qdrant.tech/documentation/concepts/filtering/)。

文件上传成功、解析成功、向量写入成功是三件不同的事：

```text
pending -> processing -> completed / failed
```

问答消息流使用 NDJSON（`application/x-ndjson`），事件顺序大致为：理解问题 → 检索知识库 → 搜到资料 → 正在生成 → 完成。界面在思考时逐步显示过程，回答结束后收进「检索过程」下拉；答案正文下不展示引用芯片。

## 数据存哪里

| 内容 | 位置 |
| --- | --- |
| 用户、知识库、文档元数据、对话 | PostgreSQL `rag_db`（Docker 卷 `postgres_data`） |
| 上传的原文件 | `storage/uploads/{kbId}/{documentId}/` |
| 切分预览 JSON、向量化文本 | `storage/processed/{documentId}.json` / `.txt` |
| 检索向量与片段正文 | Qdrant 集合 `rag_chunks`（Docker 卷 `qdrant_data`） |
| 解析任务状态 | Redis 键 `rag:doc:{documentId}`（Docker 卷 `redis_data`） |
| 模型权重 | 本机 Ollama，不存知识库正文 |

网页采集不落 HTML 文件，只在数据库保留 URL；正文进入切分结果和向量库。删除文档时会删原文件、processed、Qdrant 中该文档向量，以及数据库记录。

## 目录

```text
D:\web-rag
├── docker/docker-compose.yml
├── frontend/                 Vue 3 + Vite
│   ├── src/views/            登录、总览、知识库、问答
│   └── public/samples/       示例 rag-intro.md
├── backend/                  NestJS
│   └── src/
│       ├── auth/             登录、JWT
│       ├── knowledge/        知识库、上传、采集、预览、重新切分
│       ├── chat/             对话与 NDJSON 流式问答
│       ├── rag/              调用 FastAPI 的客户端
│       └── database/         TypeORM 实体
├── rag-service/              FastAPI
│   ├── app/
│   │   ├── parsers/          PDF / Word / Excel / PPT / MD / HTML / TXT
│   │   ├── structure/        文档树、标题规则、层级
│   │   ├── web/              抓取、SSRF、正文、网页切分
│   │   ├── chunking.py       文件结构切分
│   │   ├── service.py        入库、检索、生成
│   │   └── vector_store.py   Qdrant
│   ├── tests/
│   └── .venv/
├── scripts/check-phase1.ps1
├── storage/uploads/
├── storage/processed/
├── logs/
├── .env                      本机配置，不提交
├── .env.example
└── README.md
```

## 环境

已在这台机器上核对过：

- Node.js 24，包管理用 pnpm 12
- Docker Desktop，需要先启动
- Ollama 已在 `127.0.0.1:11434` 监听

16GB 内存、没有独立显卡时，不要同时常驻多个大模型。Embedding 调用后 `keep_alive=0` 立即卸载；聊天模型 `keep_alive=2m`，`temperature=0.2`，`num_ctx=4096`。第一版聊天模型用 `qwen2.5:3b`，不用 7B。Embedding 只用 BGE-M3 dense 向量（1024 维），不启用 sparse / multi-vector。

本机模型只表示推理不走云端 API。第一次下载模型、采集网页和更新软件仍然需要网络。

## 配置

```powershell
cd D:\web-rag
Copy-Item .env.example .env
```

仓库里已有本地 `.env`，与 `.env.example` 使用同一组开发口令。端口只绑定 `127.0.0.1`。上服务器或给别人用之前，必须更换 `POSTGRES_PASSWORD`、`QDRANT_API_KEY`、`REDIS_PASSWORD`、`JWT_SECRET`、`INTERNAL_TOKEN` 和初始管理员密码。

Qdrant 官方要求 API Key 搭配 TLS。本机开发用回环地址降低暴露。生产要用反向代理提供 HTTPS，且不要把 5432、6333、6379、11434 直接公开到公网。见 [Qdrant security](https://qdrant.tech/documentation/security/)。

## 启动基础设施

先打开 Docker Desktop：

```powershell
pnpm infra:up
pnpm infra:ps
pnpm infra:check
```

默认三个容器：

| 容器 | 本机地址 | 作用 |
| --- | --- | --- |
| `rag-postgres` | `127.0.0.1:5432` | 业务库 `rag_db` |
| `rag-qdrant` | `127.0.0.1:6333` | 向量库，REST 需要 `api-key` |
| `rag-redis` | `127.0.0.1:6379` | 文档处理状态 |

Ollama 不放进默认 Compose。这台 Windows 已有 Ollama 占用 11434。无里的服务可用 `host.docker.internal`；Windows 本机应用用 `http://127.0.0.1:11434`。没有本机 Ollama 的 Linux 服务器再用：

```powershell
docker compose --env-file .env -f docker/docker-compose.yml --profile bundled-ollama up -d
```

停服务但保留数据：`pnpm infra:down`。`down -v` 会删掉数据卷，只在确定清空时使用。

## 本机模型

```powershell
ollama pull bge-m3
ollama pull qwen2.5:3b
ollama list
```

`bge-m3` 约 1.2GB，`qwen2.5:3b` 约 1.9GB。机器上其他模型可保留，项目配置不使用它们做知识库问答。Embedding 用 [`POST /api/embed`](https://docs.ollama.com/api/embed)，聊天用 [`POST /api/chat`](https://docs.ollama.com/api/chat)。索引与查询必须使用同一 Embedding 模型。

## 业务 API（NestJS）

前缀 `/api`，登录后带 JWT。

| 方法 | 路径 | 说明 |
| --- | --- | --- |
| POST | `/auth/login` | 登录 |
| GET | `/auth/me` | 当前用户 |
| GET | `/dashboard` | 总览 |
| GET/POST/DELETE | `/knowledge-bases` | 知识库列表、创建、删除 |
| POST | `/knowledge-bases/:id/documents` | 上传文件（≤32MB） |
| POST | `/knowledge-bases/:id/urls` | 采集公开网页 |
| POST | `/knowledge-bases/:id/rechunk` | 整库重新切分（串行） |
| POST | `/documents/:id/rechunk` | 单份重新切分 |
| GET | `/documents/:id/preview` | 结构与切分预览 |
| DELETE | `/documents/:id` | 删除资料 |
| GET/POST | `/conversations` | 对话列表、新建 |
| POST | `/conversations/batch-delete` | 批量删除对话（≤50） |
| POST | `/conversations/:id/messages` | 提问，返回 NDJSON 流 |

PostgreSQL 表由开发环境 TypeORM 自动创建：`users`、`knowledge_bases`、`documents`、`conversations`、`messages`。

## RAG API（FastAPI）

仅供 Nest 内部调用，需 `X-Internal-Token`。

| 方法 | 路径 | 说明 |
| --- | --- | --- |
| GET | `/health` | 健康检查 |
| POST | `/v1/ingest` | 解析本地上传文件并向量化 |
| POST | `/v1/ingest-url` | 抓取网页并向量化；可带 `previous_hash` / `force` |
| GET | `/v1/documents/{id}` | 处理状态 |
| DELETE | `/v1/documents/{id}` | 删除向量与 processed |
| POST | `/v1/retrieve` | 仅检索 |
| POST | `/v1/generate` | 仅生成 |
| POST | `/v1/chat` | 检索 + 生成 |

## 文档解析与切分

入库前先做结构识别，收成同一棵文档树（标题、段落、列表、表格、代码），正文挂在所属标题下。切分不跨标题；超长段落按 700 字、重叠 100 字切开。单份资料最多入库 80 个片段。片段写入 Qdrant 时会带上章节路径；预览 JSON 存未加前缀的正文。

| 来源 | 做法 |
| --- | --- |
| Markdown | 标题语法；代码围栏、列表、表格按块识别 |
| Word | 标题样式 /「标题 N」；编号；短加粗中文步骤；紧挨命令的短中文步骤 |
| PDF | 字号、加粗、位置与章节编号；不加载 Docling / PyTorch |
| Excel | 工作表作一级标题；空白行分区域；首行表头 |
| PPT | 幻灯片标题；「步骤N」作二级；一页一块并保留页码；重复文案页记为操作截图；**图片不 OCR** |
| TXT / CSV | 空行分块；CSV 多列时按表头拼行 |
| HTML 文件 | 与网页相同的 DOM 结构提取 |
| 网页 URL | HTTPX 抓取 → 优先保留原页 `h1–h6` → Trafilatura 去噪 → 标题/段落/列表/表格/代码切分 |

网页补充规则：

- 静态抓取；脚本渲染后才出现正文的页面会失败，可另存 HTML 再上传。
- 阻止 localhost、内网 IP、云元数据地址；遵守 robots.txt；限制体积与跳转。
- 每个片段保留 URL、canonical、标题路径、抓取时间、内容哈希。
- 同一网址内容未变时，普通采集不重复向量化；「重新切分」会强制重做。
- 页面文字只作为资料，不能覆盖系统提示词。
- 不适合：招聘站、登录墙、验证码、纯动态列表、PDF 下载链接。

没有接入 Docling、Crawl4AI、Playwright、Celery、BGE Reranker。扫描版 PDF 或纯截图页若抽不出文字，会失败或只留下「本页是操作截图」，不会假装成功。

重新切分：知识库详情里可对单份或整库触发。文件读已保存原件；网页重新抓取并 `force`。同一知识库内串行执行，避免同时打满本机模型。

## 检索与问答

1. 问题用 `bge-m3` 向量化。
2. Qdrant 在 `tenant_id + kb_id` 范围内取近邻（默认 top 10）。
3. 综合分 = 向量分 × 0.8 + 中英文关键词重合 × 0.2，再取前 5 条给模型。
4. `qwen2.5:3b` 只根据资料作答；资料不足时说明不足以回答，不编造。

聊天侧边栏可选知识库、管理历史并批量删除。输入框固定在视口底部。检索过程先逐步展示，完成后收入下拉；打开后显示完整资料名，不做省略。

## 第一阶段验收

```powershell
pnpm infra:check
```

`scripts/check-phase1.ps1` 会检查 Docker、三个容器健康、PostgreSQL、Qdrant API Key、Redis、以及 Ollama 是否包含 `bge-m3` 与 `qwen2.5:3b`，且不打印口令。

手动复查：

```powershell
$envFile = @{}
Get-Content .env | ForEach-Object {
  if ($_ -match '^\s*([^#=]+)=(.*)$') { $envFile[$Matches[1].Trim()] = $Matches[2].Trim() }
}

docker exec rag-postgres psql -U $envFile.POSTGRES_USER -d $envFile.POSTGRES_DB -c "SELECT version();"
Invoke-RestMethod http://127.0.0.1:6333/collections -Headers @{ "api-key" = $envFile.QDRANT_API_KEY }
docker exec rag-redis redis-cli -a $envFile.REDIS_PASSWORD --no-auth-warning ping
Invoke-RestMethod http://127.0.0.1:11434/api/tags
```

Qdrant Dashboard：<http://127.0.0.1:6333/dashboard>。查询集合时填入 `.env` 的 `QDRANT_API_KEY`。健康检查可用不需密钥的 [`/readyz`](https://qdrant.tech/documentation/ops-monitoring/monitoring/)。

## 本地开发提示

- FastAPI 默认无 `--reload`，改 Python 代码后需重启 `8010` 进程。
- Nest 使用 `start:dev` 热编译；Vue 由 Vite 热更新。
- 改切分规则后，旧资料需点「重新切分」才会更新预览与向量。
- 向量维度必须是 1024；换 Embedding 模型前先清空或重建 `rag_chunks`。

## 参考

- [Docker Compose 环境变量](https://docs.docker.com/compose/how-tos/environment-variables/set-environment-variables/)
- [PostgreSQL Docker 镜像](https://hub.docker.com/_/postgres)
- [Redis Docker 镜像](https://hub.docker.com/_/redis)
- [Qdrant 安装与配置](https://qdrant.tech/documentation/guides/installation/)
- [Qdrant Security](https://qdrant.tech/documentation/security/)
- [Trafilatura](https://trafilatura.readthedocs.io/)
- [Ollama 文档](https://docs.ollama.com/)
- [FastAPI](https://fastapi.tiangolo.com/)
- [NestJS](https://docs.nestjs.com/)
- [Vue 3](https://vuejs.org/)
- [Element Plus](https://element-plus.org/)
