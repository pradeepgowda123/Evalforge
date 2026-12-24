"""Evaluation run routes: create, list, get, results, failures, cancel, and SSE progress."""

from __future__ import annotations

import asyncio
import json

from fastapi import APIRouter, Depends, Query
from fastapi.responses import StreamingResponse
from sqlalchemy.ext.asyncio import AsyncSession

from backend.app.core.database import get_db, get_session_factory
from backend.app.core.deps import get_current_user, require_writer
from backend.app.models import EvaluationRun, TestResult, User
from backend.app.schemas.evaluations import (
    EvaluationRunCreate,
    EvaluationRunResponse,
    FailureAnalysisItem,
    MetricResultResponse,
    TestResultResponse,
)
from backend.app.schemas.projects import Page
from backend.app.services.evaluation_service import (
    cancel_run,
    create_and_enqueue_run,
    get_run,
    get_run_failures,
    get_run_results,
    list_runs,
)

router = APIRouter(prefix="/api/evaluations", tags=["evaluations"])


def _run_resp(r: EvaluationRun) -> EvaluationRunResponse:
    return EvaluationRunResponse(
        id=r.id,
        organization_id=r.organization_id,
        project_id=r.project_id,
        dataset_version_id=r.dataset_version_id,
        evaluation_config_id=r.evaluation_config_id,
        model_config_id=r.model_config_id,
        prompt_id=r.prompt_id,
        name=r.name,
        status=r.status,
        cancel_requested=r.cancel_requested,
        config_hash=r.config_hash,
        config_snapshot=dict(r.config_snapshot or {}),
        judge_type=r.judge_type,
        judge_model=r.judge_model,
        warning=r.warning,
        total_cases=r.total_cases,
        completed_cases=r.completed_cases,
        overall_score=r.overall_score,
        pass_rate=r.pass_rate,
        aggregates=dict(r.aggregates or {}),
        failure_groups=list(r.failure_groups or []),
        error_message=r.error_message,
        is_baseline=r.is_baseline,
        celery_task_id=r.celery_task_id,
        started_at=r.started_at,
        completed_at=r.completed_at,
        created_at=r.created_at,
    )


def _tr_resp(tr: TestResult) -> TestResultResponse:
    return TestResultResponse(
        id=tr.id,
        run_id=tr.run_id,
        case_external_id=tr.case_external_id,
        question=tr.question,
        context=list(tr.context or []),
        reference=tr.reference,
        expected_sources=list(tr.expected_sources or []),
        answer=tr.answer,
        retrieved_sources=list(tr.retrieved_sources or []),
        retrieved_context=list(tr.retrieved_context or []),
        latency_ms=tr.latency_ms,
        tokens=tr.tokens,
        cost_usd=tr.cost_usd,
        trace_id=tr.trace_id,
        target_error=tr.target_error,
        overall_passed=tr.overall_passed,
        failure_types=list(tr.failure_types or []),
        metrics=[
            MetricResultResponse(
                metric=mr.metric,
                version=mr.version,
                score=mr.score,
                threshold=mr.threshold,
                passed=mr.passed,
                skipped=mr.skipped,
                explanation=mr.explanation,
                evidence=list(mr.evidence or []),
                error=mr.error,
                judge_model=mr.judge_model,
                judge_prompt_version=mr.judge_prompt_version,
            )
            for mr in tr.metric_results
        ],
    )


@router.post("", response_model=EvaluationRunResponse, status_code=202)
async def create_run(
    payload: EvaluationRunCreate,
    user: User = Depends(require_writer),
    db: AsyncSession = Depends(get_db),
) -> EvaluationRunResponse:
    return _run_resp(await create_and_enqueue_run(db, user, payload))


@router.get("", response_model=Page[EvaluationRunResponse])
async def list_all_runs(
    project_id: str | None = Query(None),
    limit: int = Query(50, ge=1, le=200),
    offset: int = Query(0, ge=0),
    user: User = Depends(get_current_user),
    db: AsyncSession = Depends(get_db),
) -> Page[EvaluationRunResponse]:
    items, total = await list_runs(
        db, user.organization_id, project_id=project_id, limit=limit, offset=offset
    )
    return Page(items=[_run_resp(r) for r in items], total=total, limit=limit, offset=offset)


@router.get("/{run_id}", response_model=EvaluationRunResponse)
async def get_one_run(
    run_id: str,
    user: User = Depends(get_current_user),
    db: AsyncSession = Depends(get_db),
) -> EvaluationRunResponse:
    return _run_resp(await get_run(db, user.organization_id, run_id))


@router.get("/{run_id}/results", response_model=Page[TestResultResponse])
async def get_results(
    run_id: str,
    limit: int = Query(100, ge=1, le=500),
    offset: int = Query(0, ge=0),
    user: User = Depends(get_current_user),
    db: AsyncSession = Depends(get_db),
) -> Page[TestResultResponse]:
    items, total = await get_run_results(
        db, user.organization_id, run_id, limit=limit, offset=offset
    )
    return Page(items=[_tr_resp(tr) for tr in items], total=total, limit=limit, offset=offset)


@router.get("/{run_id}/failures", response_model=list[FailureAnalysisItem])
async def get_failures(
    run_id: str,
    user: User = Depends(get_current_user),
    db: AsyncSession = Depends(get_db),
) -> list[FailureAnalysisItem]:
    return await get_run_failures(db, user.organization_id, run_id)


@router.post("/{run_id}/cancel", response_model=EvaluationRunResponse)
async def cancel(
    run_id: str,
    user: User = Depends(require_writer),
    db: AsyncSession = Depends(get_db),
) -> EvaluationRunResponse:
    return _run_resp(await cancel_run(db, user.organization_id, run_id))


@router.get("/{run_id}/events")
async def stream_events(
    run_id: str,
    user: User = Depends(get_current_user),
    db: AsyncSession = Depends(get_db),
) -> StreamingResponse:
    # Verify tenant access before opening SSE stream.
    await get_run(db, user.organization_id, run_id)
    org_id = user.organization_id

    async def event_generator():
        factory = get_session_factory()
        for _ in range(180):
            async with factory() as session:
                run = await get_run(session, org_id, run_id)
                payload = {
                    "run_id": run.id,
                    "status": run.status,
                    "completed_cases": run.completed_cases,
                    "total_cases": run.total_cases,
                    "overall_score": run.overall_score,
                    "pass_rate": run.pass_rate,
                    "judge_type": run.judge_type,
                    "warning": run.warning,
                    "cancel_requested": run.cancel_requested,
                }
            yield f"data: {json.dumps(payload)}\n\n"
            if payload["status"] in ("completed", "failed", "cancelled"):
                break
            await asyncio.sleep(0.5)

    return StreamingResponse(event_generator(), media_type="text/event-stream")
