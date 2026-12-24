"""Experiments, run comparison (via evalforge_engine.compare_runs), baseline, and alerts."""

from __future__ import annotations

from evalforge_engine import (
    CaseResult,
    ComparisonMismatchError,
    EvalCase,
    Evidence,
    FailureGroup,
    MetricAggregate,
    MetricResult,
    RunConfig,
    RunResult,
    TargetOutput,
    compare_runs,
)
from sqlalchemy import select, update
from sqlalchemy.ext.asyncio import AsyncSession
from sqlalchemy.orm import selectinload

from backend.app.core.errors import APIError
from backend.app.models import Alert, EvaluationRun, Experiment, TestResult, User
from backend.app.schemas.experiments import CompareRequest
from backend.app.services.evaluation_service import MOCK_JUDGE_WARNING, get_run
from backend.app.services.project_service import get_project


async def _run_to_engine_result(db: AsyncSession, run: EvaluationRun) -> RunResult:
    stmt = (
        select(TestResult)
        .options(selectinload(TestResult.metric_results))
        .where(TestResult.run_id == run.id, TestResult.organization_id == run.organization_id)
    )
    rows = list((await db.execute(stmt)).scalars().all())
    cases: list[CaseResult] = []
    for tr in rows:
        metrics: dict[str, MetricResult] = {}
        for mr in tr.metric_results:
            metrics[mr.metric] = MetricResult(
                metric=mr.metric,
                version=mr.version,
                score=mr.score,
                threshold=mr.threshold,
                passed=mr.passed,
                explanation=mr.explanation,
                evidence=[Evidence.from_dict(e) for e in (mr.evidence or [])],
                skipped=mr.skipped,
                error=mr.error,
                judge_model=mr.judge_model,
                judge_prompt_version=mr.judge_prompt_version,
                metadata=dict(mr.metric_metadata or {}),
            )
        cases.append(
            CaseResult(
                case_id=tr.case_external_id,
                case=EvalCase(
                    id=tr.case_external_id,
                    question=tr.question,
                    context=list(tr.context or []),
                    reference=tr.reference,
                    expected_sources=list(tr.expected_sources or []),
                ),
                output=TargetOutput(
                    case_id=tr.case_external_id,
                    answer=tr.answer,
                    retrieved_sources=list(tr.retrieved_sources or []),
                    retrieved_context=list(tr.retrieved_context or []),
                    latency_ms=tr.latency_ms,
                    tokens=tr.tokens,
                    cost_usd=tr.cost_usd,
                    trace_id=tr.trace_id,
                    error=tr.target_error,
                ),
                metrics=metrics,
                overall_passed=tr.overall_passed,
                failure_types=list(tr.failure_types or []),
            )
        )

    snap = dict(run.config_snapshot or {})
    cfg = RunConfig(
        dataset_path=f"dataset_version:{run.dataset_version_id}",
        dataset_version=str(snap.get("dataset_version_hash", "")),
        target_name=str(snap.get("target_name", "imported")),
        metrics=list(snap.get("metrics") or []),
        metric_versions=dict(snap.get("metric_versions") or {}),
        metric_thresholds=dict(snap.get("metric_thresholds") or {}),
        judge_provider=run.judge_type,
        judge_model=run.judge_model,
        judge_prompt_version=str(snap.get("judge_prompt_version", "v1")),
        config_hash=run.config_hash,
    )
    aggregates = {
        k: MetricAggregate.from_dict(v) for k, v in (run.aggregates or {}).items()
    }
    failures = [FailureGroup.from_dict(fg) for fg in (run.failure_groups or [])]
    return RunResult(
        run_id=run.id,
        timestamp=run.created_at.isoformat(),
        config=cfg,
        cases=cases,
        aggregates=aggregates,
        overall_score=run.overall_score,
        pass_rate=run.pass_rate or 0.0,
        failures=failures,
        warnings=[run.warning] if run.warning else [],
    )


async def set_baseline_run(
    db: AsyncSession, org_id: str, run_id: str
) -> EvaluationRun:
    run = await get_run(db, org_id, run_id)
    await db.execute(
        update(EvaluationRun)
        .where(
            EvaluationRun.organization_id == org_id,
            EvaluationRun.project_id == run.project_id,
        )
        .values(is_baseline=False)
    )
    run.is_baseline = True
    await db.commit()
    await db.refresh(run)
    return run


async def compare_and_record_experiment(
    db: AsyncSession,
    user: User,
    payload: CompareRequest,
) -> tuple[Experiment, list[Alert]]:
    await get_project(db, user.organization_id, payload.project_id)
    baseline_run = await get_run(db, user.organization_id, payload.baseline_run_id)
    candidate_run = await get_run(db, user.organization_id, payload.candidate_run_id)

    b_res = await _run_to_engine_result(db, baseline_run)
    c_res = await _run_to_engine_result(db, candidate_run)

    try:
        comp = compare_runs(b_res, c_res, tolerance=payload.tolerance, strict=payload.strict)
    except ComparisonMismatchError as exc:
        raise APIError(409, "comparison_mismatch", str(exc)) from exc

    comp_dict = comp.to_dict()
    if baseline_run.judge_type == "mock" or candidate_run.judge_type == "mock":
        comp_dict["warnings"].append(MOCK_JUDGE_WARNING)

    exp = Experiment(
        organization_id=user.organization_id,
        project_id=payload.project_id,
        name=payload.name.strip(),
        description=payload.description,
        baseline_run_id=baseline_run.id,
        candidate_run_id=candidate_run.id,
        comparison=comp_dict,
        passed=comp.passed,
        created_by=user.id,
    )
    db.add(exp)
    await db.flush()

    created_alerts: list[Alert] = []
    if payload.create_alerts_on_regression and not comp.passed:
        msg = (
            f"Regression detected comparing candidate {candidate_run.id} against baseline "
            f"{baseline_run.id}: dropped_metrics={comp.dropped_metrics}, "
            f"newly_failed_cases={len(comp.newly_failed_cases)}"
        )
        alert = Alert(
            organization_id=user.organization_id,
            project_id=payload.project_id,
            run_id=candidate_run.id,
            experiment_id=exp.id,
            severity="critical" if comp.dropped_metrics else "warning",
            alert_type="regression",
            message=msg,
            details={
                "baseline_run_id": baseline_run.id,
                "candidate_run_id": candidate_run.id,
                "dropped_metrics": list(comp.dropped_metrics),
                "newly_failed_case_ids": [c.case_id for c in comp.newly_failed_cases],
                "tolerance": payload.tolerance,
            },
        )
        db.add(alert)
        created_alerts.append(alert)

    await db.commit()
    await db.refresh(exp)
    for a in created_alerts:
        await db.refresh(a)
    return exp, created_alerts


async def list_experiments(
    db: AsyncSession, org_id: str, project_id: str | None = None
) -> list[Experiment]:
    conds = [Experiment.organization_id == org_id]
    if project_id:
        conds.append(Experiment.project_id == project_id)
    stmt = select(Experiment).where(*conds).order_by(Experiment.created_at.desc())
    return list((await db.execute(stmt)).scalars().all())


async def list_alerts(
    db: AsyncSession, org_id: str, project_id: str | None = None
) -> list[Alert]:
    conds = [Alert.organization_id == org_id]
    if project_id:
        conds.append(Alert.project_id == project_id)
    stmt = select(Alert).where(*conds).order_by(Alert.created_at.desc())
    return list((await db.execute(stmt)).scalars().all())
