from __future__ import annotations

import secrets
from typing import Any

from fastapi import APIRouter, Depends, Header, HTTPException
from pydantic import BaseModel, Field

from app.config import settings
from app.evaluation import (
    StrategyConfig,
    compare_strategies,
    load_dataset,
    run_dataset,
    save_report,
)
from app.runtime import runtime

router = APIRouter(prefix="/v1/evaluation", tags=["evaluation"])


def require_token(x_internal_token: str = Header(default="")) -> None:
    expected = settings.internal_token
    if not expected or not secrets.compare_digest(x_internal_token, expected):
        raise HTTPException(status_code=401, detail="内部调用凭证无效")


class StrategyBody(BaseModel):
    name: str = "hybrid"
    mode: str = "hybrid"
    retrieval_top_k: int = 6
    rerank_top_k: int = 3
    use_reranker: bool = True
    expand_parents: bool = True


class RunBody(BaseModel):
    dataset: str = Field(default="sample_v1.json", description="数据集文件名或绝对路径")
    mode: str = Field(default="offline", description="offline | live")
    strategy: StrategyBody = Field(default_factory=StrategyBody)
    tenant_id: str = "eval"
    kb_id: str = "eval"
    include_generation: bool = False
    persist: bool = True


class CompareBody(BaseModel):
    dataset: str = "sample_v1.json"
    mode: str = "offline"
    strategies: list[StrategyBody] = Field(default_factory=list)
    tenant_id: str = "eval"
    kb_id: str = "eval"
    primary_metric: str = "recall@5"
    include_generation: bool = False
    persist: bool = True


@router.post("/run", dependencies=[Depends(require_token)])
async def evaluation_run(body: RunBody) -> dict[str, Any]:
    try:
        dataset = load_dataset(body.dataset)
    except FileNotFoundError as error:
        raise HTTPException(status_code=404, detail=str(error)) from error
    except ValueError as error:
        raise HTTPException(status_code=400, detail=str(error)) from error

    strategy = StrategyConfig.from_dict(body.strategy.model_dump())
    retriever = None
    generator = None
    if body.mode == "live":
        if runtime.rag is None:
            raise HTTPException(status_code=503, detail="RAG 服务尚未就绪")
        retriever = runtime.rag.retriever
        if body.include_generation:
            generator = runtime.rag.generator
    try:
        result = await run_dataset(
            dataset,
            strategy=strategy,
            mode=body.mode,
            retriever=retriever,
            generator=generator,
            tenant_id=body.tenant_id,
            kb_id=body.kb_id,
        )
    except ValueError as error:
        raise HTTPException(status_code=400, detail=str(error)) from error
    except Exception as error:
        raise HTTPException(status_code=502, detail=str(error)[:500]) from error

    if body.persist:
        paths = save_report({**result, "kind": "run"}, prefix="run")
        result["report_paths"] = paths
    return result


@router.post("/compare", dependencies=[Depends(require_token)])
async def evaluation_compare(body: CompareBody) -> dict[str, Any]:
    try:
        dataset = load_dataset(body.dataset)
    except FileNotFoundError as error:
        raise HTTPException(status_code=404, detail=str(error)) from error
    except ValueError as error:
        raise HTTPException(status_code=400, detail=str(error)) from error

    strategies = [StrategyConfig.from_dict(item.model_dump()) for item in body.strategies] or None
    retriever = None
    generator = None
    if body.mode == "live":
        if runtime.rag is None:
            raise HTTPException(status_code=503, detail="RAG 服务尚未就绪")
        retriever = runtime.rag.retriever
        if body.include_generation:
            generator = runtime.rag.generator
    try:
        return await compare_strategies(
            dataset,
            strategies,
            mode=body.mode,
            retriever=retriever,
            generator=generator,
            tenant_id=body.tenant_id,
            kb_id=body.kb_id,
            primary_metric=body.primary_metric,
            persist=body.persist,
        )
    except ValueError as error:
        raise HTTPException(status_code=400, detail=str(error)) from error
    except Exception as error:
        raise HTTPException(status_code=502, detail=str(error)[:500]) from error
