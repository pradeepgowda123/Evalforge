"""ModelConfig (encrypted credentials), versioned Prompts, and EvaluationConfig services."""

from __future__ import annotations

import json
from pathlib import Path
from typing import Any

from sqlalchemy import func, select
from sqlalchemy.ext.asyncio import AsyncSession

from backend.app.core.errors import APIError
from backend.app.core.security import encrypt_secret
from backend.app.models import EvaluationConfig, ModelConfig, Prompt, User
from backend.app.schemas.configs import (
    EvaluationConfigCreate,
    ModelConfigCreate,
    PromptCreate,
)
from backend.app.services.project_service import get_project

PRESETS_DIR = Path(__file__).resolve().parent.parent / "presets"


def get_techvault_preset() -> dict[str, Any]:
    path = PRESETS_DIR / "techvault_chat.json"
    return json.loads(path.read_text(encoding="utf-8"))


async def create_model_config(
    db: AsyncSession, user: User, payload: ModelConfigCreate
) -> ModelConfig:
    if payload.project_id:
        await get_project(db, user.organization_id, payload.project_id)

    mc = ModelConfig(
        organization_id=user.organization_id,
        project_id=payload.project_id,
        name=payload.name.strip(),
        target_type=payload.target_type,
        provider=payload.provider,
        model_name=payload.model_name,
        endpoint_url=payload.endpoint_url,
        headers_encrypted=encrypt_secret(json.dumps(payload.headers)) if payload.headers else None,
        api_key_encrypted=encrypt_secret(payload.api_key) if payload.api_key else None,
        config_json=dict(payload.config_json),
    )
    db.add(mc)
    await db.commit()
    await db.refresh(mc)
    return mc


async def list_model_configs(
    db: AsyncSession, org_id: str, project_id: str | None = None
) -> list[ModelConfig]:
    conds = [ModelConfig.organization_id == org_id]
    if project_id:
        conds.append(ModelConfig.project_id == project_id)
    stmt = select(ModelConfig).where(*conds).order_by(ModelConfig.created_at.desc())
    return list((await db.execute(stmt)).scalars().all())


async def get_model_config(db: AsyncSession, org_id: str, config_id: str) -> ModelConfig:
    mc = (
        await db.execute(
            select(ModelConfig).where(
                ModelConfig.id == config_id,
                ModelConfig.organization_id == org_id,
            )
        )
    ).scalar_one_or_none()
    if mc is None:
        raise APIError(404, "model_config_not_found", f"ModelConfig '{config_id}' not found")
    return mc


async def create_prompt(db: AsyncSession, user: User, payload: PromptCreate) -> Prompt:
    await get_project(db, user.organization_id, payload.project_id)
    max_ver = (
        await db.execute(
            select(func.max(Prompt.version)).where(
                Prompt.project_id == payload.project_id,
                Prompt.name == payload.name.strip(),
                Prompt.organization_id == user.organization_id,
            )
        )
    ).scalar_one()
    next_ver = int(max_ver or 0) + 1
    p = Prompt(
        organization_id=user.organization_id,
        project_id=payload.project_id,
        name=payload.name.strip(),
        version=next_ver,
        template=payload.template,
        created_by=user.id,
    )
    db.add(p)
    await db.commit()
    await db.refresh(p)
    return p


async def list_prompts(
    db: AsyncSession, org_id: str, project_id: str | None = None
) -> list[Prompt]:
    conds = [Prompt.organization_id == org_id]
    if project_id:
        conds.append(Prompt.project_id == project_id)
    stmt = select(Prompt).where(*conds).order_by(Prompt.created_at.desc())
    return list((await db.execute(stmt)).scalars().all())


async def create_evaluation_config(
    db: AsyncSession, user: User, payload: EvaluationConfigCreate
) -> EvaluationConfig:
    await get_project(db, user.organization_id, payload.project_id)
    ec = EvaluationConfig(
        organization_id=user.organization_id,
        project_id=payload.project_id,
        name=payload.name.strip(),
        metrics=list(payload.metrics),
        metric_thresholds=dict(payload.metric_thresholds),
        judge_type=payload.judge_type,
        judge_model=payload.judge_model,
        judge_host=payload.judge_host,
        judge_prompt_version=payload.judge_prompt_version,
    )
    db.add(ec)
    await db.commit()
    await db.refresh(ec)
    return ec


async def list_evaluation_configs(
    db: AsyncSession, org_id: str, project_id: str | None = None
) -> list[EvaluationConfig]:
    conds = [EvaluationConfig.organization_id == org_id]
    if project_id:
        conds.append(EvaluationConfig.project_id == project_id)
    stmt = select(EvaluationConfig).where(*conds).order_by(EvaluationConfig.created_at.desc())
    return list((await db.execute(stmt)).scalars().all())
