from __future__ import annotations

import base64
from pathlib import Path

import httpx

from app.config import settings
from app.core.logging import get_logger
from app.structure.elements import Document, Element
from app.structure.hierarchy import assign_hierarchy

logger = get_logger(__name__)

CAPTION_PROMPT = (
    "请把这张图片里对检索有用的信息转成简洁中文文字。"
    "优先提取：可见文字（原样抄录）、图表含义、步骤说明、关键数字与标签。"
    "不要编造图片中没有的内容；若几乎无信息，只回复「无有效文字」。"
)


def enrich_document_images(document: Document, path: Path) -> Document:
    """Extract images from the source file, caption with Qwen-VL, inject as text elements.

    If the configured vision model is missing, skip quietly and keep the normal text pipeline.
    """
    if not settings.vision_caption_enabled:
        return document

    from app.vision.status import describe_vision_status, resolve_vision_model

    status = describe_vision_status()
    vision_model = resolve_vision_model()
    if not vision_model:
        # Fall back to previous extract/chunk behavior — do not fail ingest.
        document.warnings.append(status["message"])
        document.metadata["vision_skipped"] = True
        logger.info("vision caption skipped: model unavailable (%s)", settings.ollama_vision_model)
        return document

    path = Path(path)
    images = _extract_images(path, document.file_type)
    if not images:
        return document

    limit = max(0, int(settings.vision_max_images_per_doc))
    selected = images[:limit] if limit else images
    captioned = 0
    failures = 0
    new_elements: list[Element] = []

    for item in selected:
        text, ok = caption_image_bytes(
            item["bytes"],
            mime=item.get("mime") or "image/png",
            model=vision_model,
        )
        if not ok:
            failures += 1
            # Ollama busy / timed out: don't burn minutes on the rest of the deck.
            if failures >= 2:
                document.warnings.append(
                    f"图片转写连续失败 {failures} 次，已跳过剩余图片并继续文字切分"
                )
                logger.warning(
                    "vision caption aborted after consecutive failures document=%s failures=%s",
                    document.document_id,
                    failures,
                )
                break
            continue
        failures = 0
        if not text or text.strip() in {"无有效文字", "无有效文字。"}:
            continue
        page = item.get("page")
        body = f"【图片转写】{text.strip()}"
        new_elements.append(
            Element(
                "paragraph",
                body,
                page=page,
                parser="vision-qwen",
                confidence=0.7,
                metadata={
                    "from_image": True,
                    "vision_model": vision_model,
                    "image_index": item.get("index"),
                },
            )
        )
        captioned += 1

    if not new_elements:
        document.warnings.append("已检测到图片处理模型，但本次未得到可用图片文字；已按普通文字切分")
        return document

    # Insert captions after existing same-page content when page is known; else append.
    merged = list(document.elements)
    by_page: dict[int | None, list[Element]] = {}
    for element in new_elements:
        by_page.setdefault(element.page, []).append(element)

    for page, caps in by_page.items():
        if page is None:
            merged.extend(caps)
            continue
        insert_at = len(merged)
        for index in range(len(merged) - 1, -1, -1):
            if merged[index].page == page:
                insert_at = index + 1
                break
        for offset, cap in enumerate(caps):
            merged.insert(insert_at + offset, cap)

    document.elements = assign_hierarchy(merged)
    document.warnings.append(
        f"已用 {vision_model} 转写 {captioned}/{len(selected)} 张图片为文字后再切分"
    )
    document.metadata["vision_captions"] = captioned
    logger.info(
        "vision captioned document=%s images=%s captions=%s model=%s",
        document.document_id,
        len(selected),
        captioned,
        vision_model,
    )
    return document


def caption_image_bytes(
    data: bytes, *, mime: str = "image/png", model: str | None = None
) -> tuple[str, bool]:
    """Return (caption, ok). ok=False means request failed/timed out (not empty caption)."""
    if not data or len(data) < 64:
        return "", True
    encoded = base64.b64encode(data).decode("ascii")
    payload = {
        "model": model or settings.ollama_vision_model,
        "stream": False,
        "think": False,
        "messages": [
            {
                "role": "user",
                "content": CAPTION_PROMPT,
                "images": [encoded],
            }
        ],
        "options": {
            "temperature": 0.1,
            "num_predict": int(settings.vision_num_predict),
        },
    }
    try:
        with httpx.Client(
            base_url=settings.ollama_base_url,
            timeout=httpx.Timeout(connect=30.0, read=float(settings.vision_timeout_seconds), write=60.0, pool=30.0),
        ) as client:
            response = client.post("/api/chat", json=payload)
            response.raise_for_status()
            message = (response.json() or {}).get("message") or {}
            return str(message.get("content") or "").strip(), True
    except Exception as error:
        logger.warning("vision caption failed: %s", error)
        return "", False


def _extract_images(path: Path, file_type: str) -> list[dict]:
    suffix = path.suffix.lower()
    kind = (file_type or suffix.lstrip(".")).lower()
    if kind in {"pdf"} or suffix == ".pdf":
        return _images_from_pdf(path)
    if kind in {"pptx", "ppt"} or suffix == ".pptx":
        return _images_from_pptx(path)
    if kind in {"docx", "doc"} or suffix == ".docx":
        return _images_from_docx(path)
    return []


def _images_from_pdf(path: Path) -> list[dict]:
    import pymupdf

    images: list[dict] = []
    min_side = int(settings.vision_min_image_side)
    with pymupdf.open(str(path)) as doc:
        for page_index, page in enumerate(doc, start=1):
            plain = (page.get_text("text") or "").strip()
            # Scanned / image-heavy page: render whole page once.
            if len(plain) < 40:
                try:
                    pix = page.get_pixmap(matrix=pymupdf.Matrix(1.5, 1.5), alpha=False)
                    if min(pix.width, pix.height) >= min_side:
                        images.append(
                            {
                                "bytes": pix.tobytes("png"),
                                "mime": "image/png",
                                "page": page_index,
                                "index": f"page-{page_index}",
                            }
                        )
                        continue
                except Exception as error:
                    logger.warning("pdf page render failed page=%s: %s", page_index, error)

            for img_index, img in enumerate(page.get_images(full=True) or []):
                xref = img[0]
                try:
                    extracted = doc.extract_image(xref)
                except Exception:
                    continue
                raw = extracted.get("image") or b""
                if len(raw) < 800:
                    continue
                width = int(extracted.get("width") or 0)
                height = int(extracted.get("height") or 0)
                if width and height and min(width, height) < min_side:
                    continue
                ext = str(extracted.get("ext") or "png").lower()
                mime = "image/jpeg" if ext in {"jpg", "jpeg"} else f"image/{ext}"
                images.append(
                    {
                        "bytes": raw,
                        "mime": mime,
                        "page": page_index,
                        "index": f"p{page_index}-{img_index}",
                    }
                )
    return images


def _images_from_pptx(path: Path) -> list[dict]:
    from pptx import Presentation
    from pptx.enum.shapes import MSO_SHAPE_TYPE

    images: list[dict] = []
    presentation = Presentation(str(path))
    for page_index, slide in enumerate(presentation.slides, start=1):
        for shape_index, shape in enumerate(slide.shapes):
            if shape.shape_type != MSO_SHAPE_TYPE.PICTURE:
                continue
            try:
                blob = shape.image.blob
            except Exception:
                continue
            if len(blob) < 800:
                continue
            content_type = str(getattr(shape.image, "content_type", "") or "image/png")
            images.append(
                {
                    "bytes": blob,
                    "mime": content_type,
                    "page": page_index,
                    "index": f"slide-{page_index}-{shape_index}",
                }
            )
    return images


def _images_from_docx(path: Path) -> list[dict]:
    from docx import Document as DocxDocument

    images: list[dict] = []
    document = DocxDocument(str(path))
    for index, rel in enumerate(document.part.related_parts.values()):
        content_type = str(getattr(rel, "content_type", "") or "")
        if not content_type.startswith("image/"):
            continue
        try:
            blob = rel.blob
        except Exception:
            continue
        if len(blob) < 800:
            continue
        images.append(
            {
                "bytes": blob,
                "mime": content_type,
                "page": None,
                "index": f"docx-{index}",
            }
        )
    return images
