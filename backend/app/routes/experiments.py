"""Experiments, comparison, baseline, and alerts routes."""

from __future__ import annotations

from fastapi import APIRouter, Depends, Query
from sqlalchemy.ext.asyncio import AsyncSession

from backend.app.core.database import get_db
from backend.app.core.deps import get_current_user, require_writer
from backend.app.models import Alert, Experiment, User
from backend.app.routes.evaluations import _run_resp
from backend.app.schemas.evaluations import EvaluationRunResponse
from backend.app.schemas.experiments import AlertResponse, CompareRequest, ExperimentResponse
from backend.app.services.experiment_service import (
    compare_and_record_experiment,
    list_alerts,
    list_experiments,
    set_baseline_run,
)

router = APIRouter(prefix="/api", tags=["experiments"])


def _exp_resp(e: Experiment) -> ExperimentResponse:
    warnings = (e.comparison or {}).get("warnings") or []
    mock_warn = next((w for w in warnings if "judge_type=mock" in w), None)
    return ExperimentResponse(
        id=e.id,
        organization_id=e.organization_id,
        project_id=e.project_id,
        name=e.name,
        description=e.description,
        baseline_run_id=e.baseline_run_id,
        candidate_run_id=e.candidate_run_id,
        comparison=dict(e.comparison or {}),
        passed=e.passed,
        judge_warning=mock_warn,
        created_at=e.created_at,
    )


def _alert_resp(a: Alert) -> AlertResponse:
    return AlertResponse(
        id=a.id,
        organization_id=a.organization_id,
        project_id=a.project_id,
        run_id=a.run_id,
        experiment_id=a.experiment_id,
        severity=a.severity,
        alert_type=a.alert_type,
        message=a.message,
        details=dict(a.details or {}),
        acknowledged=a.acknowledged,
        created_at=a.created_at,
    )


@router.post("/experiments/compare", response_model=ExperimentResponse, status_code=201)
async def compare(
    payload: CompareRequest,
    user: User = Depends(require_writer),
    db: AsyncSession = Depends(get_db),
) -> ExperimentResponse:
    exp, _alerts = await compare_and_record_experiment(db, user, payload)
    return _exp_resp(exp)


@router.get("/experiments", response_model=list[ExperimentResponse])
async def get_experiments(
    project_id: str | None = Query(None),
    user: User = Depends(get_current_user),
    db: AsyncSession = Depends(get_db),
) -> list[ExperimentResponse]:
    items = await list_experiments(db, user.organization_id, project_id=project_id)
    return [_exp_resp(e) for e in items]


@router.post("/evaluations/{run_id}/baseline", response_model=EvaluationRunResponse)
async def set_baseline(
    run_id: str,
    user: User = Depends(require_writer),
    db: AsyncSession = Depends(get_db),
) -> EvaluationRunResponse:
    return _run_resp(await set_baseline_run(db, user.organization_id, run_id))


@router.get("/alerts", response_model=list[AlertResponse])
async def get_alerts(
    project_id: str | None = Query(None),
    user: User = Depends(get_current_user),
    db: AsyncSession = Depends(get_db),
) -> list[AlertResponse]:
    items = await list_alerts(db, user.organization_id, project_id=project_id)
    return [_alert_resp(a) for a in items]
