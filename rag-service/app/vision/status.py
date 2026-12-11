from __future__ import annotations

import re
import time
from typing import Any

import httpx

from app.config import settings
from app.core.logging import get_logger

logger = get_logger(__name__)

_CACHE: dict[str, Any] = {"at": 0.0, "payload": None}
_CACHE_TTL_SECONDS = 15.0

_NON_ALNUM = re.compile(r"[^a-z0-9]+")


def _normalize_name(name: str) -> str:
    return str(name or "").strip().lower()


def _canonical(name: str) -> str:
    """Collapse separators so qwen2.5-vl / qwen2.5vl / qwen2_5_vl align."""
    return _NON_ALNUM.sub("", _normalize_name(name))


def _base_and_tag(name: str) -> tuple[str, str]:
    raw = _normalize_name(name)
    if ":" in raw:
        base, tag = raw.split(":", 1)
        return base, tag
    return raw, ""


def model_name_matches(installed: str, wanted: str) -> bool:
    left = _normalize_name(installed)
    right = _normalize_name(wanted)
    if not left or not right:
        return False
    if left == right:
        return True

    left_base, left_tag = _base_and_tag(left)
    right_base, right_tag = _base_and_tag(right)
    left_c = _canonical(left_base)
    right_c = _canonical(right_base)

    if left_c == right_c:
        if not right_tag or not left_tag:
            return True
        return left_tag == right_tag or left_tag.startswith(right_tag) or right_tag.startswith(left_tag)

    # Prefix / contains on canonical base (qwen25vl7b vs qwen25vl)
    if left_c.startswith(right_c) or right_c.startswith(left_c):
        return True

    # Loose: installed name starts with wanted full string (with or without tag)
    if left.startswith(right) or right.startswith(left):
        return True
    return False


def find_matching_model(installed: list[str], wanted: str) -> str | None:
    exact = next((name for name in installed if _normalize_name(name) == _normalize_name(wanted)), None)
    if exact:
        return exact
    for name in installed:
        if model_name_matches(name, wanted):
            return name
    return None


def _looks_like_vision_model(name: str) -> bool:
    canon = _canonical(name)
    markers = ("vl", "vision", "llava", "minicpmv", "moondream", "bakllava", "qwen2vl", "qwen25vl")
    return any(marker in canon for marker in markers)


def _looks_like_embed_model(name: str) -> bool:
    canon = _canonical(name)
    markers = ("bge", "embed", "e5", "nomic", "gte", "mxbai")
    return any(marker in canon for marker in markers)


def list_installed_model_names() -> list[str]:
    try:
        with httpx.Client(
            base_url=settings.ollama_base_url,
            timeout=httpx.Timeout(connect=5.0, read=10.0, write=10.0, pool=5.0),
        ) as client:
            response = client.get("/api/tags")
            response.raise_for_status()
            models = response.json().get("models") or []
            return [str(item.get("name") or "") for item in models if item.get("name")]
    except Exception as error:
        logger.warning("list ollama models failed: %s", error)
        return []


def vision_model_available(installed: list[str] | None = None) -> bool:
    if not settings.vision_caption_enabled:
        return False
    names = installed if installed is not None else list_installed_model_names()
    if find_matching_model(names, settings.ollama_vision_model):
        return True
    # Fallback: any installed multimodal-looking model when configured name is a qwen-vl family.
    wanted_c = _canonical(_base_and_tag(settings.ollama_vision_model)[0])
    if "vl" in wanted_c or "vision" in wanted_c:
        return any(_looks_like_vision_model(name) for name in names)
    return False


def resolve_vision_model(installed: list[str] | None = None) -> str | None:
    names = installed if installed is not None else list_installed_model_names()
    matched = find_matching_model(names, settings.ollama_vision_model)
    if matched:
        return matched
    for name in names:
        if _looks_like_vision_model(name):
            return name
    return None


def describe_role(
    *,
    role: str,
    wanted: str,
    installed: list[str],
    required: bool = True,
    enabled: bool = True,
    classifier=None,
) -> dict[str, Any]:
    matched = find_matching_model(installed, wanted)
    if matched is None and classifier is not None:
        for name in installed:
            if classifier(name):
                matched = name
                break
    available = bool(matched) if enabled else False
    if not enabled:
        message = f"{role} 已关闭"
    elif available:
        message = f"已识别：{matched}" + (f"（配置为 {wanted}）" if matched != wanted else "")
    elif required:
        message = f"未识别到 {wanted}。请确认 Ollama 已启动，并执行 ollama pull {wanted}"
    else:
        message = f"未识别到 {wanted}（可选）"
    return {
        "role": role,
        "wanted": wanted,
        "matched": matched,
        "available": available,
        "enabled": enabled,
        "message": message,
    }


def describe_vision_status(installed: list[str] | None = None) -> dict[str, Any]:
    now = time.monotonic()
    cached = _CACHE.get("payload")
    if cached is not None and now - float(_CACHE.get("at") or 0) < _CACHE_TTL_SECONDS and installed is None:
        return dict(cached)

    names = installed if installed is not None else list_installed_model_names()
    enabled = bool(settings.vision_caption_enabled)
    model = settings.ollama_vision_model
    matched = resolve_vision_model(names) if enabled else None
    available = bool(matched) if enabled else False

    if not enabled:
        message = "图片理解已关闭（VISION_CAPTION_ENABLED=false），将按普通文字提取与切分。"
    elif available:
        message = f"已识别图片处理模型：{matched}" + (f"（配置目标 {model}）" if matched != model else "")
    else:
        message = (
            f"未识别到图片处理模型（需要 {model} 或同类视觉模型，如 qwen2.5-vl / llava）。"
            f"当前将跳过图片转写，按普通文字提取与切分。"
            f"如需开启，可执行：ollama pull {model}"
        )

    payload = {
        "enabled": enabled,
        "model": model,
        "matched": matched,
        "available": available,
        "message": message,
        "candidates": [name for name in names if _looks_like_vision_model(name)],
    }
    if installed is None:
        _CACHE["at"] = now
        _CACHE["payload"] = dict(payload)
    return payload


def describe_model_roster(installed: list[str], runtime: dict[str, Any] | None = None) -> dict[str, Any]:
    current = runtime or {}
    chat_wanted = str(current.get("chat_model") or settings.ollama_chat_model)
    embed_wanted = str(current.get("embed_model") or settings.ollama_embed_model)
    vision = describe_vision_status(installed)
    chat = describe_role(role="chat", wanted=chat_wanted, installed=installed, required=True)
    embed = describe_role(
        role="embed",
        wanted=embed_wanted,
        installed=installed,
        required=True,
        classifier=_looks_like_embed_model,
    )
    return {
        "chat": chat,
        "embed": embed,
        "vision": vision,
        "ollama_reachable": True,
        "installed_count": len(installed),
    }


def annotate_models(models: list[dict[str, Any]], roster: dict[str, Any]) -> list[dict[str, Any]]:
    chat_m = (roster.get("chat") or {}).get("matched")
    embed_m = (roster.get("embed") or {}).get("matched")
    vision_m = (roster.get("vision") or {}).get("matched")
    out: list[dict[str, Any]] = []
    for item in models:
        name = str(item.get("name") or "")
        roles: list[str] = []
        if chat_m and model_name_matches(name, chat_m):
            roles.append("chat")
        if embed_m and model_name_matches(name, embed_m):
            roles.append("embed")
        if vision_m and model_name_matches(name, vision_m):
            roles.append("vision")
        elif _looks_like_vision_model(name) and "vision" not in roles:
            roles.append("vision-candidate")
        elif _looks_like_embed_model(name) and "embed" not in roles:
            roles.append("embed-candidate")
        payload = dict(item)
        payload["roles"] = roles
        out.append(payload)
    return out


def clear_status_cache() -> None:
    _CACHE["at"] = 0.0
    _CACHE["payload"] = None
