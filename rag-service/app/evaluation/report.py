from __future__ import annotations

import json
from datetime import datetime, timezone
from pathlib import Path
from typing import Any

from app.evaluation.dataset import reports_dir


def _fmt(metrics: dict[str, Any]) -> list[str]:
    lines: list[str] = []
    for key in sorted(metrics.keys()):
        value = metrics[key]
        if isinstance(value, float):
            lines.append(f"- `{key}`: {value:.4f}")
        else:
            lines.append(f"- `{key}`: {value}")
    return lines


def render_markdown(payload: dict[str, Any]) -> str:
    lines = [
        f"# RAG Evaluation Report",
        "",
        f"- generated_at: `{payload.get('generated_at')}`",
        f"- kind: `{payload.get('kind')}`",
        "",
    ]
    if payload.get("kind") == "compare":
        lines.append("## Strategy comparison")
        lines.append("")
        lines.append("| strategy | recall@5 | mrr | ndcg@5 | faithfulness | citation_accuracy |")
        lines.append("|---|---:|---:|---:|---:|---:|")
        for item in payload.get("strategies") or []:
            summary = item.get("summary") or {}
            retrieval = summary.get("retrieval") or {}
            generation = summary.get("generation") or {}
            name = (item.get("strategy") or {}).get("name") or item.get("name") or "?"
            lines.append(
                "| {name} | {r5:.4f} | {mrr:.4f} | {n5:.4f} | {faith:.4f} | {cite:.4f} |".format(
                    name=name,
                    r5=float(retrieval.get("recall@5") or 0),
                    mrr=float(retrieval.get("mrr") or 0),
                    n5=float(retrieval.get("ndcg@5") or 0),
                    faith=float(generation.get("faithfulness") or 0),
                    cite=float(generation.get("citation_accuracy") or 0),
                )
            )
        lines.append("")
        winner = payload.get("winner") or {}
        if winner:
            lines.append("## Winner (by primary metric)")
            lines.append("")
            lines.append(
                f"Primary metric `{winner.get('metric')}` → **{winner.get('strategy')}** "
                f"= `{winner.get('value')}`"
            )
            lines.append("")
            lines.append(
                "> 说明：胜出仅相对本报告内策略与标注集，不代表全局最优。"
            )
            lines.append("")
    else:
        summary = payload.get("summary") or {}
        lines.append("## Retrieval")
        lines.extend(_fmt(summary.get("retrieval") or {}))
        lines.append("")
        lines.append("## Generation")
        lines.extend(_fmt(summary.get("generation") or {}))
        lines.append("")
        by_category = summary.get("by_category") or {}
        if by_category:
            lines.append("## By category")
            lines.append("")
            for name, block in by_category.items():
                lines.append(f"### {name}")
                lines.append(f"- cases: {block.get('cases')}")
                lines.extend(_fmt((block.get("retrieval") or {})))
                lines.append("")
    return "\n".join(lines).rstrip() + "\n"


def save_report(payload: dict[str, Any], *, prefix: str = "run") -> dict[str, str]:
    stamp = datetime.now(timezone.utc).strftime("%Y%m%dT%H%M%SZ")
    run_id = str(payload.get("run_id") or stamp)
    base = reports_dir() / f"{prefix}_{run_id}"
    json_path = Path(str(base) + ".json")
    md_path = Path(str(base) + ".md")
    enriched = {
        **payload,
        "generated_at": datetime.now(timezone.utc).isoformat(),
    }
    json_path.write_text(json.dumps(enriched, ensure_ascii=False, indent=2), encoding="utf-8")
    md_path.write_text(render_markdown(enriched), encoding="utf-8")
    return {"json": str(json_path), "markdown": str(md_path)}
