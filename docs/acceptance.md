# End-to-end acceptance

Run against a fresh or known-good local stack. Check each box only with evidence.

## Infra

- [ ] `pnpm infra:up` 后 Postgres / Redis / Qdrant healthy
- [ ] `GET /health`（RAG）与 Nest health 正常
- [ ] Ollama 可列出 `bge-m3`、`qwen3.5:9b`
- [ ] 「模型配置」页能识别聊天 / 向量；看图模型有则标已识别，无则提示可跳过

## Auth & users

- [ ] 使用管理员账号登录
- [ ] `/users` 仅管理员可见；可创建普通用户
- [ ] 普通用户无法打开 `/users`
- [ ] 停用用户后无法登录

## Knowledge & ingest

- [ ] 创建知识库
- [ ] 上传 PDF / Markdown / DOCX / PPTX / XLSX 至少各 1 个（或本机已有格式）
- [ ] 文档状态到 `completed`，可看 Chunk / 大纲预览
- [ ] URL 采集一条网页并可问答

## Retrieval & chat

- [ ] 问答页选择知识库并提问，出现流式回答
- [ ] 右侧内容滚动时，左侧主导航保持固定（不跟着整页滚走）
- [ ] 无相关资料时拒答，不胡编

## Regression tests

```powershell
pnpm test:rag
pnpm --filter backend test
```

Expected: rag-service pytest green（允许依赖探测 skip）；backend unit tests green.
