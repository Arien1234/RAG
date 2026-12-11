# Generation & Citations

检索出的 sources 先做**轻量预处理**（去重、按章节主题归组），再识别问题意图，最后一次 LLM 调用完成理解与成文。无可靠资料则拒答，不调 LLM。

## Pipeline

```text
question + history + sources
  → refuse gate（空 / 低分）
  → prepare_sources（近重复删除、主题归组；不跨文档合并事实）
  → detect_intent（规则，无额外模型调用）
  → Prompt（System + 分组资料 + 组织要求）
  → Ollama stream（可自动续写截断）
  → citation validate / strip invalid
  → answer + mapped citations
```

## Intent（规则）

`concept` / `process` / `architecture` / `analysis` / `comparison` / `howto` / `summary` / `fact`

只影响 Prompt 中的组织提示，不改变检索结果本身。

## Prompt 原则

- 在证据约束下重组表达：通顺、专业，但不编造。
- **格式由模型自主决定**：段落 / `1. 2. 3.` / 无序列表 / 表格 / 代码可按内容混用；禁止固定模板，也禁止两个极端（永远清单或永远禁止列表）。
- 合并重复、保留冲突与技术细节；模块名/技术名可适度加粗。
- 事实句末 `[n]` 引用；前端渲染 Markdown，并合并过碎的短句空行。

## APIs

- `POST /v1/generate/stream` — NDJSON `delta` 然后 `meta`（含 `intent` / `context_stats`）
- `POST /v1/generate` — `{ answer, refuse, citation, latency_ms, intent, ... }`
- `POST /v1/chat` — retrieve + generate

## Config

| Key | Default | Meaning |
|---|---|---|
| `HISTORY_TURNS` | 4 | 多轮保留对数 |
| `MIN_SOURCE_SCORE` | 0 | 低于阈值拒答 |
| `CITATION_OVERLAP` | true | 引用与原文需有词重叠 |

Runtime：`PUT /v1/settings`（`history_turns` / `min_source_score` / `citation_overlap`）。
