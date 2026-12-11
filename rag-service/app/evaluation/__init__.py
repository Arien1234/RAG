"""RAG evaluation harness (Phase 7)."""

from app.evaluation.compare import compare_strategies
from app.evaluation.dataset import load_dataset, reports_dir, save_dataset
from app.evaluation.metrics_generation import aggregate_generation, score_generation_case
from app.evaluation.metrics_retrieval import aggregate_retrieval, score_retrieval_case
from app.evaluation.models import EvalCase, EvalDataset, StrategyConfig
from app.evaluation.report import render_markdown, save_report
from app.evaluation.runner import run_dataset, score_case_offline

__all__ = [
    "EvalCase",
    "EvalDataset",
    "StrategyConfig",
    "aggregate_generation",
    "aggregate_retrieval",
    "compare_strategies",
    "load_dataset",
    "render_markdown",
    "reports_dir",
    "run_dataset",
    "save_dataset",
    "save_report",
    "score_case_offline",
    "score_generation_case",
    "score_retrieval_case",
]
