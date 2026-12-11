from __future__ import annotations

import json
from pathlib import Path

from app.config import repo_root
from app.evaluation.models import EvalDataset


def default_dataset_dir() -> Path:
    path = repo_root() / "rag-service" / "evaluation" / "datasets"
    path.mkdir(parents=True, exist_ok=True)
    return path


def reports_dir() -> Path:
    path = repo_root() / "storage" / "evaluation"
    path.mkdir(parents=True, exist_ok=True)
    return path


def load_dataset(path: str | Path) -> EvalDataset:
    target = Path(path)
    if not target.is_file():
        builtin = default_dataset_dir() / path
        if builtin.is_file():
            target = builtin
        else:
            raise FileNotFoundError(f"找不到评估集：{path}")
    raw = json.loads(target.read_text(encoding="utf-8"))
    if not isinstance(raw, dict):
        raise ValueError("评估集必须是 JSON 对象")
    dataset = EvalDataset.from_dict(raw)
    if not dataset.cases:
        raise ValueError("评估集没有用例")
    return dataset


def save_dataset(dataset: EvalDataset, path: str | Path) -> Path:
    target = Path(path)
    target.parent.mkdir(parents=True, exist_ok=True)
    target.write_text(json.dumps(dataset.to_dict(), ensure_ascii=False, indent=2), encoding="utf-8")
    return target
