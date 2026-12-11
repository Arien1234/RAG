from __future__ import annotations

import hashlib
from pathlib import Path


def file_content_hash(path: Path) -> str:
    digest = hashlib.sha256()
    with Path(path).open("rb") as handle:
        while True:
            block = handle.read(1024 * 1024)
            if not block:
                break
            digest.update(block)
    return digest.hexdigest()


def text_content_hash(text: str) -> str:
    return hashlib.sha256(text.encode("utf-8")).hexdigest()


def chunks_content_hash(pieces: list[dict]) -> str:
    joined = "\n\x1e\n".join(str(item.get("body") or item.get("content") or "") for item in pieces)
    return text_content_hash(joined)
