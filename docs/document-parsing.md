# Document Parsing

## Unified model

- `Document`: `document_id`, `filename`, `file_type`, `title`, `source`, `metadata`, `elements`, `warnings`
- `Element`: `type/text/page` (legacy primary fields) plus `table_data`, `image_reference`, `metadata`, aliases `element_type` / `content` / `page_number`

## Parser routing

| Format | Parser | Notes |
| --- | --- | --- |
| PDF | `PdfParser` (PyMuPDF, pypdf fallback) | Tables via `find_tables`; scanned pages warn / fail clearly |
| Word | `WordParser` | Heading styles + heuristics; tables keep `table_data` |
| Excel | `ExcelParser` | Sheet name, headers, row numbers, merged cells |
| PPT | `PptParser` | Slide number, title/body/notes/tables |
| Markdown / TXT / CSV / HTML | dedicated parsers | CSV/HTML not forced through Docling |
| Web URL | existing `app.web` pipeline | SSRF + Trafilatura/DOM |

Optional: set `DOCLING_ENABLED=true` and install `docling` to try Docling first for PDF/DOCX/PPTX; failures fall back to native parsers.

## Image → text (Qwen vision)

After native parse, if `VISION_CAPTION_ENABLED=true`:

1. Check whether `OLLAMA_VISION_MODEL` (default `qwen2.5vl:7b`) is installed in Ollama.
2. **If missing**: skip image captioning, keep the previous text extract + chunk path; Settings page shows a warning.
3. **If present**: extract images from PDF / PPTX / DOCX (scanned pages may be rendered), caption via Ollama multimodal chat, inject `【图片转写】…` paragraphs, then chunk.

Optional install: `ollama pull qwen2.5vl:7b`.

## Failure contract

Parsers raise `ParseError` with a human-readable `message` and `parser` name. Ingest maps this to document `failed` status — content is never silently dropped.
