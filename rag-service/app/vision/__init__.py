"""Vision captioning via Ollama multimodal models (e.g. Qwen-VL)."""

from app.vision.caption import enrich_document_images
from app.vision.status import describe_vision_status, resolve_vision_model, vision_model_available

__all__ = [
    "enrich_document_images",
    "describe_vision_status",
    "resolve_vision_model",
    "vision_model_available",
]
