# Deployment

## Topology

```text
Docker Compose（本机/服务器）
  ├─ PostgreSQL
  ├─ Redis
  └─ Qdrant

Host processes
  ├─ NestJS   :3100   （业务 API / 鉴权 / 编排）
  ├─ FastAPI  :8010   （解析 / 检索 / 生成 / 评估）
  ├─ Celery worker（solo，Windows）
  ├─ Vue Vite / 静态前端
  └─ Ollama   :11434
```

## Prerequisites

1. Docker Desktop / Compose
2. Node 20+、pnpm
3. Python 3.11+（`rag-service/.venv`）
4. Ollama：`bge-m3`、`qwen3.5:9b`

## Boot sequence (Windows)

```powershell
cd D:\web-rag
copy .env.example .env   # 若尚未配置
# 修改 INTERNAL_TOKEN / JWT / ADMIN_PASSWORD / POSTGRES_PASSWORD

pnpm infra:up
pnpm install
cd rag-service; python -m venv .venv; .\.venv\Scripts\pip install -r requirements.txt; cd ..

# 三个终端
pnpm dev:rag
pnpm dev:worker
pnpm dev
```

健康检查：

```powershell
pnpm infra:check
Invoke-RestMethod http://127.0.0.1:8010/health
Invoke-RestMethod http://127.0.0.1:3100/api/health
```

## Security checklist before production

- [ ] 修改 `ADMIN_PASSWORD`、`INTERNAL_TOKEN`、JWT secret、Postgres 口令
- [ ] `APP_ENV=production` 且关闭 TypeORM `synchronize`（改用迁移）
- [ ] 仅内网暴露 8010；对外只开 Nest / 反向代理
- [ ] 限制上传类型与大小；定期备份 Postgres + `storage/`

## Ops notes

- Windows Celery 使用 `--pool=solo`
- 无 Worker 时文档会停在 `pending`；调试可临时 `RAG_TASK_BACKEND=asyncio`
- 评估报告：`storage/evaluation/*.md`
- 索引元数据：`storage/index_meta.json` / `storage/processed/`
