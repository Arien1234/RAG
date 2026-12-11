# 切分说明

默认路径：**结构感知分组 →（可选）语义切分 → Parent-Child**。  
不是「先全文 embedding 再聚类」；语义切分只在**过长正文分组**上找相邻句主题边界。

实现位于 `rag-service/app/chunking/`（自研流水线）。递归切分与语义断点**借鉴** LangChain `RecursiveCharacterTextSplitter` / SemanticChunker 的算法思想，**未引入** `langchain` 依赖。

## 整体流程

```text
上传文件
  → 解析成统一 Element（标题、段落、表格、代码…）
  →（可选）图片交给 Qwen 视觉模型转成「【图片转写】…」文字
  → 按章节路径 / 页码分组（不同章节不合并；PDF 不跨页合并）
  → table / code 走专用切分（不与正文混合）
  → paragraph / list：
       短文本 → Token 打包（text_pack；默认 child≈900、overlap≈120）
       长文本 → BGE-M3 语义断点 → 短块合并 → 超长递归字符兜底
       （语义失败则回退 text_pack；超长单元优先递归分隔符再按 token 校验）
  → Parent-Child
  → 质量检查 → 预览 JSON → 最终 Chunk Embedding / Qdrant
```

## 规则（`CHUNK_STRATEGY=structure`）

1. **标题当边界**：更新 `section_path` / `heading_path`，正文不把标题当普通句向量化。
2. **同节同页段落可合并**，再进入长度 / 语义判断。
3. **表格 / 代码 / 列表结构**不进普通语义切分（列表仅在过长连续叙述时才可能触发）。
4. **语义切分**（可关）：相邻句窗口 Embedding → `distance=1-cos` → 断点阈值（默认 `percentile`，另支持 `standard_deviation` / `interquartile`）；语义块默认句间不重叠。
5. **递归字符兜底**：语义块仍超过 `SEMANTIC_MAX_CHUNK_LENGTH`（默认 700）时，用递归分隔符（段落 → 行 → 中英句末 → 分号/逗号 → 空格 → 字符）+ `SEMANTIC_RECURSIVE_OVERLAP`（默认 100）切开；结构路径超长正文同样优先递归再按 token 校验。
6. **Parent-Child**：子块检索，父块扩上下文。
7. **可选 Hybrid**：`CHUNK_STRATEGY=hybrid` + Docling（默认关，需额外安装）。
8. **数量上限**：可检索片段超过 `MAX_CHUNKS`（默认 80）时截断并在任务结果中明确提示，不静默丢弃。

细节与配置见 `docs/semantic-chunking.md`。

## 图片

`VISION_CAPTION_ENABLED=true` 且本机有视觉模型时，抽图转写后再走同一套切分；无模型则跳过。

## 配置

| 配置 | 默认 | 说明 |
| --- | --- | --- |
| `CHUNK_STRATEGY` | `structure` | `structure` / `hybrid`（Docling） |
| `PARENT_CHILD_ENABLED` | true | 父子块 |
| `CHUNK_SIZE` / `CHUNK_OVERLAP` | 900 / 120 | 子块 token 预算与重叠（runtime 可覆盖） |
| `SEMANTIC_*` | 见语义文档 | 自适应语义切分 |
| `VISION_*` | — | 图片转写 |

## API

- `POST /v1/chunk/inspect`（返回 `semanticStats`）
- `GET /v1/documents/{id}/chunk-quality`

## 对比实验

```powershell
cd D:\web-rag\rag-service
.\.venv\Scripts\python -m pytest tests\chunking -q
.\.venv\Scripts\python scripts\ab_semantic_chunking.py
.\.venv\Scripts\python scripts\ab_semantic_chunking.py --live
```
