"""Evaluation run lifecycle: snapshot, budget guard, incremental engine execution, cancel, failures."""

from __future__ import annotations

import json
import logging
import os
from datetime import datetime, timezone
from typing import Any

from evalforge_engine import (
    CaseResult,
    EvalCase,
    EvalRunner,
    FAILURE_SUGGESTIONS,
    HTTPTargetAdapter,
    ImportedTargetAdapter,
    LLMTargetAdapter,
    RunConfig,
    TargetOutput,
    build_judge,
    compute_config_hash,
    registry,
    summarize_case_results,
)
from sqlalchemy import func, select
from sqlalchemy.ext.asyncio import AsyncSession
from sqlalchemy.orm import selectinload

from backend.app.core.config import get_settings
from backend.app.core.database import get_session_factory
from backend.app.core.errors import APIError
from backend.app.core.security import decrypt_secret
from backend.app.models import (
    EvaluationConfig,
    EvaluationRun,
    MetricResultRecord,
    ModelConfig,
    Prompt,
    TestCase,
    TestResult,
    User,
)
from backend.app.schemas.evaluations import EvaluationRunCreate, FailureAnalysisItem
from backend.app.services.budget import enforce_budget_guard
from backend.app.services.dataset_service import get_dataset_version
from backend.app.services.project_service import get_project

logger = logging.getLogger(__name__)

MOCK_JUDGE_WARNING = (
    "judge_type=mock: MockJudge scores are deterministic rule-based estimates "
    "(can severely under-score long real answers) and MUST NOT be presented as real LLM quality."
)


def _warning_for_judge(judge_type: str) -> str | None:
    return MOCK_JUDGE_WARNING if judge_type == "mock" else None


def _build_target_adapter(
    model_cfg: ModelConfig | None,
    imported_outputs: list[dict[str, Any]],
    prompt: Prompt | None,
) -> ImportedTargetAdapter | LLMTargetAdapter | HTTPTargetAdapter:
    if model_cfg is None or model_cfg.target_type == "imported":
        outputs_by_id: dict[str, TargetOutput] = {}
        for row in imported_outputs:
            out = TargetOutput.from_dict(row)
            outputs_by_id[out.case_id] = out
        return ImportedTargetAdapter(outputs_by_id)

    if model_cfg.target_type == "llm":
        template = prompt.template if prompt else None
        kwargs: dict[str, Any] = {
            "provider": model_cfg.provider or "ollama",
            "model": model_cfg.model_name or "qwen2.5:3b",
            "prompt_version": f"v{prompt.version}" if prompt else "v1",
            "temperature": float(model_cfg.config_json.get("temperature", 0.0)),
            "max_tokens": int(model_cfg.config_json.get("max_tokens", 512)),
            "timeout_s": float(model_cfg.config_json.get("timeout_s", 60.0)),
        }
        if template:
            kwargs["prompt_template"] = template
        return LLMTargetAdapter(**kwargs)

    if model_cfg.target_type == "http":
        if not model_cfg.endpoint_url:
            raise ValueError("HTTP ModelConfig missing endpoint_url")
        headers: dict[str, str] = {}
        if model_cfg.headers_encrypted:
            headers = json.loads(decrypt_secret(model_cfg.headers_encrypted) or "{}")
        auth_bearer = decrypt_secret(model_cfg.api_key_encrypted) if model_cfg.api_key_encrypted else None
        return HTTPTargetAdapter(
            url=model_cfg.endpoint_url,
            headers=headers,
            auth_bearer=auth_bearer,
            field_mapping=model_cfg.config_json.get("field_mapping"),
            static_payload=model_cfg.config_json.get("static_payload"),
            timeout_s=float(model_cfg.config_json.get("timeout_s", 60.0)),
        )

    raise ValueError(f"Unsupported target_type '{model_cfg.target_type}'")


def _default_judge_model(judge_type: str) -> str:
    return {
        "mock": "mock-deterministic-v1",
        "ollama": "qwen2.5:7b",
        "openai": "gpt-4o-mini",
        "gemini": "gemini-1.5-flash",
    }.get(judge_type, judge_type)


async def create_and_enqueue_run(
    db: AsyncSession,
    user: User,
    payload: EvaluationRunCreate,
) -> EvaluationRun:
    await get_project(db, user.organization_id, payload.project_id)
    version = await get_dataset_version(db, user.organization_id, payload.dataset_version_id)

    eval_cfg: EvaluationConfig | None = None
    if payload.evaluation_config_id:
        eval_cfg = (
            await db.execute(
                select(EvaluationConfig).where(
                    EvaluationConfig.id == payload.evaluation_config_id,
                    EvaluationConfig.organization_id == user.organization_id,
                )
            )
        ).scalar_one_or_none()
        if eval_cfg is None:
            raise APIError(404, "evaluation_config_not_found", "EvaluationConfig not found")

    model_cfg: ModelConfig | None = None
    if payload.model_config_id:
        model_cfg = (
            await db.execute(
                select(ModelConfig).where(
                    ModelConfig.id == payload.model_config_id,
                    ModelConfig.organization_id == user.organization_id,
                )
            )
        ).scalar_one_or_none()
        if model_cfg is None:
            raise APIError(404, "model_config_not_found", "ModelConfig not found")

    prompt: Prompt | None = None
    if payload.prompt_id:
        prompt = (
            await db.execute(
                select(Prompt).where(
                    Prompt.id == payload.prompt_id,
                    Prompt.organization_id == user.organization_id,
                )
            )
        ).scalar_one_or_none()
        if prompt is None:
            raise APIError(404, "prompt_not_found", "Prompt not found")

    metrics = list(eval_cfg.metrics if eval_cfg else payload.metrics)
    if not metrics:
        raise APIError(400, "invalid_metrics", "At least one metric is required")
    metric_versions: dict[str, str] = {}
    metric_thresholds: dict[str, float] = {}
    merged_thresholds = {
        **(eval_cfg.metric_thresholds if eval_cfg else {}),
        **payload.metric_thresholds,
    }
    for name in metrics:
        try:
            m = registry.get(name)
        except KeyError as exc:
            raise APIError(400, "unknown_metric", f"Metric '{name}' is not registered") from exc
        metric_versions[name] = m.version
        metric_thresholds[name] = float(merged_thresholds.get(name, m.default_threshold))

    judge_type = eval_cfg.judge_type if eval_cfg else payload.judge.judge_type
    judge_model = (
        (eval_cfg.judge_model if eval_cfg else payload.judge.judge_model)
        or _default_judge_model(judge_type)
    )
    judge_host = eval_cfg.judge_host if eval_cfg else payload.judge.judge_host
    judge_prompt_version = (
        eval_cfg.judge_prompt_version if eval_cfg else payload.judge.judge_prompt_version
    )

    case_count = int(
        (
            await db.execute(
                select(func.count(TestCase.id)).where(
                    TestCase.dataset_version_id == version.id,
                    TestCase.organization_id == user.organization_id,
                )
            )
        ).scalar_one()
    )
    if case_count == 0:
        raise APIError(400, "empty_dataset", "Dataset version has no test cases")

    # Enforce budget guard before queueing (Learning 4).
    budget = enforce_budget_guard(
        case_count=case_count,
        metrics=metrics,
        judge_type=judge_type,
        is_demo=payload.is_demo,
    )

    snapshot = {
        "dataset_version_id": version.id,
        "dataset_version_hash": version.version_hash,
        "target_type": model_cfg.target_type if model_cfg else "imported",
        "target_name": model_cfg.name if model_cfg else "imported",
        "target_provider": model_cfg.provider if model_cfg else "imported",
        "target_model": model_cfg.model_name if model_cfg else None,
        "target_endpoint_url": model_cfg.endpoint_url if model_cfg else None,
        "prompt_id": prompt.id if prompt else None,
        "prompt_version": prompt.version if prompt else None,
        "metrics": metrics,
        "metric_versions": metric_versions,
        "metric_thresholds": metric_thresholds,
        "judge_type": judge_type,
        "judge_model": judge_model,
        "judge_host": judge_host,
        "judge_prompt_version": judge_prompt_version,
        "concurrency": payload.concurrency,
        "top_k": payload.top_k,
        "use_ragas": payload.use_ragas,
        "budget_estimate": {
            "case_count": budget.case_count,
            "judge_metric_count": budget.judge_metric_count,
            "estimated_judge_seconds": budget.estimated_judge_seconds,
            "estimated_cost_usd": budget.estimated_cost_usd,
        },
    }
    cfg_hash = compute_config_hash(snapshot)

    run = EvaluationRun(
        organization_id=user.organization_id,
        project_id=payload.project_id,
        dataset_version_id=version.id,
        evaluation_config_id=eval_cfg.id if eval_cfg else None,
        model_config_id=model_cfg.id if model_cfg else None,
        prompt_id=prompt.id if prompt else None,
        name=payload.name.strip() or f"run-{cfg_hash[:8]}",
        status="queued",
        cancel_requested=False,
        config_hash=cfg_hash,
        config_snapshot=snapshot,
        imported_outputs=list(payload.imported_outputs or []),
        judge_type=judge_type,
        judge_model=judge_model,
        warning=_warning_for_judge(judge_type),
        total_cases=case_count,
        completed_cases=0,
        created_by=user.id,
    )
    db.add(run)
    await db.commit()
    await db.refresh(run)

    # Enqueue Celery task (respects CELERY_TASK_ALWAYS_EAGER in tests/local mode).
    from backend.app.worker.tasks import execute_evaluation_run_task

    settings = get_settings()
    if settings.celery_task_always_eager:
        await execute_evaluation_run_async(run.id, existing_db=db)
        await db.refresh(run)
    else:
        async_result = execute_evaluation_run_task.delay(run.id)
        run.celery_task_id = async_result.id
        await db.commit()
        await db.refresh(run)

    return run


async def execute_evaluation_run_async(
    run_id: str,
    existing_db: AsyncSession | None = None,
) -> None:
    """Execute an evaluation run incrementally, persisting each case result as it completes."""
    if existing_db is not None:
        await _execute_run_with_session(existing_db, run_id)
        return
    factory = get_session_factory()
    async with factory() as db:
        await _execute_run_with_session(db, run_id)


async def _execute_run_with_session(db: AsyncSession, run_id: str) -> None:
    if True:
        run = (
            await db.execute(select(EvaluationRun).where(EvaluationRun.id == run_id))
        ).scalar_one_or_none()
        if run is None:
            logger.warning("evaluation_run_missing", extra={"run_id": run_id})
            return
        if run.cancel_requested or run.status == "cancelled":
            run.status = "cancelled"
            run.completed_at = datetime.now(timezone.utc)
            await db.commit()
            return

        run.status = "running"
        run.started_at = datetime.now(timezone.utc)
        await db.commit()

        try:
            tc_rows = list(
                (
                    await db.execute(
                        select(TestCase)
                        .where(TestCase.dataset_version_id == run.dataset_version_id)
                        .order_by(TestCase.created_at.asc())
                    )
                )
                .scalars()
                .all()
            )
            cases = [
                EvalCase(
                    id=tc.external_id,
                    question=tc.question,
                    context=list(tc.context or []),
                    reference=tc.reference,
                    expected_sources=list(tc.expected_sources or []),
                    metadata=dict(tc.case_metadata or {}),
                )
                for tc in tc_rows
            ]

            model_cfg: ModelConfig | None = None
            if run.model_config_id:
                model_cfg = (
                    await db.execute(select(ModelConfig).where(ModelConfig.id == run.model_config_id))
                ).scalar_one_or_none()

            prompt: Prompt | None = None
            if run.prompt_id:
                prompt = (
                    await db.execute(select(Prompt).where(Prompt.id == run.prompt_id))
                ).scalar_one_or_none()

            snap = dict(run.config_snapshot or {})
            target = _build_target_adapter(model_cfg, list(run.imported_outputs or []), prompt)

            if snap.get("judge_type") == "ollama" and snap.get("judge_host"):
                os.environ["OLLAMA_HOST"] = str(snap["judge_host"])

            judge = build_judge(
                provider=str(snap.get("judge_type", "mock")),
                model=snap.get("judge_model"),
                prompt_version=str(snap.get("judge_prompt_version", "v1")),
                timeout_s=180.0,
            )

            runner = EvalRunner(
                judge=judge,
                thresholds=dict(snap.get("metric_thresholds") or {}),
                concurrency=int(snap.get("concurrency", 1)),
                use_ragas=bool(snap.get("use_ragas", False)),
                top_k=snap.get("top_k"),
            )

            metrics = list(snap.get("metrics") or [])
            completed_results: list[CaseResult] = []
            cancelled = False

            for cr in runner.iter_run(cases, target, metrics):
                # Persist per-case result immediately so SSE/polling sees live progress.
                tr = TestResult(
                    organization_id=run.organization_id,
                    run_id=run.id,
                    case_external_id=cr.case_id,
                    question=cr.case.question,
                    context=list(cr.case.context),
                    reference=cr.case.reference,
                    expected_sources=list(cr.case.expected_sources),
                    answer=cr.output.answer,
                    retrieved_sources=list(cr.output.retrieved_sources),
                    retrieved_context=list(cr.output.retrieved_context),
                    latency_ms=cr.output.latency_ms,
                    tokens=cr.output.tokens,
                    cost_usd=cr.output.cost_usd,
                    trace_id=cr.output.trace_id,
                    target_error=cr.output.error,
                    overall_passed=cr.overall_passed,
                    failure_types=list(cr.failure_types),
                )
                db.add(tr)
                await db.flush()

                for mr in cr.metrics.values():
                    db.add(
                        MetricResultRecord(
                            organization_id=run.organization_id,
                            run_id=run.id,
                            test_result_id=tr.id,
                            metric=mr.metric,
                            version=mr.version,
                            score=mr.score,
                            threshold=mr.threshold,
                            passed=mr.passed,
                            skipped=mr.skipped,
                            explanation=mr.explanation,
                            evidence=[e.to_dict() for e in mr.evidence],
                            error=mr.error,
                            judge_model=mr.judge_model,
                            judge_prompt_version=mr.judge_prompt_version,
                            metric_metadata=dict(mr.metadata or {}),
                        )
                    )

                completed_results.append(cr)
                run.completed_cases = len(completed_results)
                await db.commit()

                # Check cancellation flag between cases.
                cancel_flag = (
                    await db.execute(
                        select(EvaluationRun.cancel_requested).where(EvaluationRun.id == run.id)
                    )
                ).scalar_one()
                if cancel_flag:
                    cancelled = True
                    break

            engine_cfg = RunConfig(
                dataset_path=f"dataset_version:{run.dataset_version_id}",
                dataset_version=str(snap.get("dataset_version_hash", "")),
                target_name=target.name,
                metrics=metrics,
                metric_versions=dict(snap.get("metric_versions") or {}),
                metric_thresholds=dict(snap.get("metric_thresholds") or {}),
                target_config=target.config_snapshot(),
                judge_provider=judge.provider_name,
                judge_model=judge.model,
                judge_prompt_version=judge.prompt_version,
                concurrency=int(snap.get("concurrency", 1)),
                use_ragas=bool(snap.get("use_ragas", False)),
                config_hash=run.config_hash,
            )

            summary = summarize_case_results(
                config=engine_cfg,
                results=completed_results,
                thresholds=dict(snap.get("metric_thresholds") or {}),
                run_id=run.id,
            )
            run.overall_score = summary.overall_score
            run.pass_rate = summary.pass_rate
            run.aggregates = {k: v.to_dict() for k, v in summary.aggregates.items()}
            run.failure_groups = [fg.to_dict() for fg in summary.failures]
            run.status = "cancelled" if cancelled else "completed"
            run.completed_at = datetime.now(timezone.utc)
            await db.commit()
        except Exception as exc:
            logger.exception("evaluation_run_failed", extra={"run_id": run_id})
            run.status = "failed"
            run.error_message = f"{type(exc).__name__}: {exc}"
            run.completed_at = datetime.now(timezone.utc)
            await db.commit()


async def list_runs(
    db: AsyncSession,
    org_id: str,
    project_id: str | None = None,
    limit: int = 50,
    offset: int = 0,
) -> tuple[list[EvaluationRun], int]:
    conds = [EvaluationRun.organization_id == org_id]
    if project_id:
        conds.append(EvaluationRun.project_id == project_id)
    total = (await db.execute(select(func.count(EvaluationRun.id)).where(*conds))).scalar_one()
    stmt = (
        select(EvaluationRun)
        .where(*conds)
        .order_by(EvaluationRun.created_at.desc())
        .limit(limit)
        .offset(offset)
    )
    return list((await db.execute(stmt)).scalars().all()), int(total)


async def get_run(db: AsyncSession, org_id: str, run_id: str) -> EvaluationRun:
    run = (
        await db.execute(
            select(EvaluationRun).where(
                EvaluationRun.id == run_id,
                EvaluationRun.organization_id == org_id,
            )
        )
    ).scalar_one_or_none()
    if run is None:
        raise APIError(404, "run_not_found", f"EvaluationRun '{run_id}' not found")
    return run


async def cancel_run(db: AsyncSession, org_id: str, run_id: str) -> EvaluationRun:
    run = await get_run(db, org_id, run_id)
    if run.status in ("completed", "failed", "cancelled"):
        return run
    run.cancel_requested = True
    if run.status == "queued":
        run.status = "cancelled"
        run.completed_at = datetime.now(timezone.utc)
    await db.commit()
    await db.refresh(run)
    return run


async def get_run_results(
    db: AsyncSession,
    org_id: str,
    run_id: str,
    limit: int = 100,
    offset: int = 0,
) -> tuple[list[TestResult], int]:
    await get_run(db, org_id, run_id)
    total = (
        await db.execute(
            select(func.count(TestResult.id)).where(
                TestResult.run_id == run_id,
                TestResult.organization_id == org_id,
            )
        )
    ).scalar_one()
    stmt = (
        select(TestResult)
        .options(selectinload(TestResult.metric_results))
        .where(TestResult.run_id == run_id, TestResult.organization_id == org_id)
        .order_by(TestResult.created_at.asc())
        .limit(limit)
        .offset(offset)
    )
    return list((await db.execute(stmt)).scalars().all()), int(total)


async def get_run_failures(
    db: AsyncSession, org_id: str, run_id: str
) -> list[FailureAnalysisItem]:
    run = await get_run(db, org_id, run_id)
    stmt = (
        select(TestResult)
        .options(selectinload(TestResult.metric_results))
        .where(
            TestResult.run_id == run_id,
            TestResult.organization_id == org_id,
            TestResult.overall_passed.is_(False),
        )
        .order_by(TestResult.created_at.asc())
    )
    rows = list((await db.execute(stmt)).scalars().all())
    items: list[FailureAnalysisItem] = []
    for tr in rows:
        failed_metrics = [mr for mr in tr.metric_results if not mr.skipped and not mr.passed]
        if not failed_metrics and tr.target_error:
            items.append(
                FailureAnalysisItem(
                    case_external_id=tr.case_external_id,
                    question=tr.question,
                    context=list(tr.retrieved_context or tr.context),
                    answer=tr.answer,
                    reference=tr.reference,
                    failed_metric="target_error",
                    expected="Valid target response",
                    actual=tr.target_error,
                    score=0.0,
                    threshold=1.0,
                    evidence=[],
                    failure_types=list(tr.failure_types),
                    suggestion=FAILURE_SUGGESTIONS["target_error"],
                    judge_type=run.judge_type,
                    warning=run.warning,
                )
            )
            continue
        for mr in failed_metrics:
            primary_ft = tr.failure_types[0] if tr.failure_types else "wrong_answer"
            items.append(
                FailureAnalysisItem(
                    case_external_id=tr.case_external_id,
                    question=tr.question,
                    context=list(tr.retrieved_context or tr.context),
                    answer=tr.answer,
                    reference=tr.reference,
                    failed_metric=mr.metric,
                    expected=f"score meets threshold ({mr.threshold:.2f})",
                    actual=f"score={mr.score if mr.score is not None else 'N/A'} ({mr.explanation})",
                    score=mr.score,
                    threshold=mr.threshold,
                    evidence=list(mr.evidence or []),
                    failure_types=list(tr.failure_types),
                    suggestion=FAILURE_SUGGESTIONS.get(primary_ft, "Inspect failed case evidence."),
                    judge_type=run.judge_type,
                    warning=run.warning,
                )
            )
    return items
