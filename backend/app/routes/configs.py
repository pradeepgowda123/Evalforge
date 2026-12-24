"""Model configs, versioned prompts, evaluation configs, and TechVault preset routes."""

from __future__ import annotations

from typing import Any

from fastapi import APIRouter, Depends, Query
from sqlalchemy.ext.asyncio import AsyncSession

from backend.app.core.database import get_db
from backend.app.core.deps import get_current_user, require_writer
from backend.app.models import EvaluationConfig, ModelConfig, Prompt, User
from backend.app.schemas.configs import (
    EvaluationConfigCreate,
    EvaluationConfigResponse,
    ModelConfigCreate,
    ModelConfigResponse,
    PromptCreate,
    PromptResponse,
)
from backend.app.services.config_service import (
    create_evaluation_config,
    create_model_config,
    create_prompt,
    get_techvault_preset,
    list_evaluation_configs,
    list_model_configs,
    list_prompts,
)

router = APIRouter(prefix="/api", tags=["configs"])


def _mc_resp(mc: ModelConfig) -> ModelConfigResponse:
    return ModelConfigResponse(
        id=mc.id,
        organization_id=mc.organization_id,
        project_id=mc.project_id,
        name=mc.name,
        target_type=mc.target_type,
        provider=mc.provider,
        model_name=mc.model_name,
        endpoint_url=mc.endpoint_url,
        has_api_key=bool(mc.api_key_encrypted),
        has_headers=bool(mc.headers_encrypted),
        config_json=dict(mc.config_json or {}),
        created_at=mc.created_at,
        updated_at=mc.updated_at,
    )


def _p_resp(p: Prompt) -> PromptResponse:
    return PromptResponse(
        id=p.id,
        organization_id=p.organization_id,
        project_id=p.project_id,
        name=p.name,
        version=p.version,
        template=p.template,
        created_at=p.created_at,
    )


def _ec_resp(ec: EvaluationConfig) -> EvaluationConfigResponse:
    return EvaluationConfigResponse(
        id=ec.id,
        organization_id=ec.organization_id,
        project_id=ec.project_id,
        name=ec.name,
        metrics=list(ec.metrics or []),
        metric_thresholds=dict(ec.metric_thresholds or {}),
        judge_type=ec.judge_type,
        judge_model=ec.judge_model,
        judge_host=ec.judge_host,
        judge_prompt_version=ec.judge_prompt_version,
        created_at=ec.created_at,
    )


@router.get("/presets/techvault")
async def techvault_preset() -> dict[str, Any]:
    return get_techvault_preset()


@router.post("/model-configs", response_model=ModelConfigResponse, status_code=201)
async def add_model_config(
    payload: ModelConfigCreate,
    user: User = Depends(require_writer),
    db: AsyncSession = Depends(get_db),
) -> ModelConfigResponse:
    return _mc_resp(await create_model_config(db, user, payload))


@router.get("/model-configs", response_model=list[ModelConfigResponse])
async def get_model_configs(
    project_id: str | None = Query(None),
    user: User = Depends(get_current_user),
    db: AsyncSession = Depends(get_db),
) -> list[ModelConfigResponse]:
    items = await list_model_configs(db, user.organization_id, project_id=project_id)
    return [_mc_resp(mc) for mc in items]


@router.post("/prompts", response_model=PromptResponse, status_code=201)
async def add_prompt(
    payload: PromptCreate,
    user: User = Depends(require_writer),
    db: AsyncSession = Depends(get_db),
) -> PromptResponse:
    return _p_resp(await create_prompt(db, user, payload))


@router.get("/prompts", response_model=list[PromptResponse])
async def get_prompts(
    project_id: str | None = Query(None),
    user: User = Depends(get_current_user),
    db: AsyncSession = Depends(get_db),
) -> list[PromptResponse]:
    items = await list_prompts(db, user.organization_id, project_id=project_id)
    return [_p_resp(p) for p in items]


@router.post("/eval-configs", response_model=EvaluationConfigResponse, status_code=201)
async def add_eval_config(
    payload: EvaluationConfigCreate,
    user: User = Depends(require_writer),
    db: AsyncSession = Depends(get_db),
) -> EvaluationConfigResponse:
    return _ec_resp(await create_evaluation_config(db, user, payload))


@router.get("/eval-configs", response_model=list[EvaluationConfigResponse])
async def get_eval_configs(
    project_id: str | None = Query(None),
    user: User = Depends(get_current_user),
    db: AsyncSession = Depends(get_db),
) -> list[EvaluationConfigResponse]:
    items = await list_evaluation_configs(db, user.organization_id, project_id=project_id)
    return [_ec_resp(ec) for ec in items]
