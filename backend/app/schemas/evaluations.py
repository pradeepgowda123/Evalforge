"""Evaluation run, result, failure analysis, and budget schemas."""

from __future__ import annotations

from datetime import datetime
from typing import Any, Literal

from pydantic import BaseModel, Field


class JudgeSpec(BaseModel):
    judge_type: Literal["mock", "ollama", "openai", "gemini"] = "mock"
    judge_model: str | None = None
    judge_host: str | None = None
    judge_prompt_version: str = "v1"


class EvaluationRunCreate(BaseModel):
    project_id: str
    dataset_version_id: str
    name: str = Field(default="", max_length=200)
    evaluation_config_id: str | None = None
    model_config_id: str | None = None
    prompt_id: str | None = None
    metrics: list[str] = Field(default_factory=lambda: ["faithfulness", "answer_correctness", "answer_relevancy", "retrieval"])
    metric_thresholds: dict[str, float] = Field(default_factory=dict)
    judge: JudgeSpec = Field(default_factory=JudgeSpec)
    imported_outputs: list[dict[str, Any]] | None = None
    concurrency: int = Field(default=1, ge=1, le=8)
    top_k: int | None = Field(default=None, ge=1, le=100)
    use_ragas: bool = False
    is_demo: bool = False


class EvaluationRunResponse(BaseModel):
    id: str
    organization_id: str
    project_id: str
    dataset_version_id: str
    evaluation_config_id: str | None
    model_config_id: str | None
    prompt_id: str | None
    name: str
    status: str
    cancel_requested: bool
    config_hash: str
    config_snapshot: dict[str, Any]
    judge_type: str
    judge_model: str
    warning: str | None
    total_cases: int
    completed_cases: int
    overall_score: float | None
    pass_rate: float | None
    aggregates: dict[str, Any]
    failure_groups: list[dict[str, Any]]
    error_message: str | None
    is_baseline: bool
    celery_task_id: str | None
    started_at: datetime | None
    completed_at: datetime | None
    created_at: datetime


class MetricResultResponse(BaseModel):
    metric: str
    version: str
    score: float | None
    threshold: float
    passed: bool
    skipped: bool
    explanation: str
    evidence: list[dict[str, Any]]
    error: str | None
    judge_model: str | None
    judge_prompt_version: str | None


class TestResultResponse(BaseModel):
    id: str
    run_id: str
    case_external_id: str
    question: str
    context: list[str]
    reference: str | None
    expected_sources: list[str]
    answer: str
    retrieved_sources: list[str]
    retrieved_context: list[str]
    latency_ms: float | None
    tokens: int | None
    cost_usd: float | None
    trace_id: str | None
    target_error: str | None
    overall_passed: bool
    failure_types: list[str]
    metrics: list[MetricResultResponse]


class FailureAnalysisItem(BaseModel):
    case_external_id: str
    question: str
    context: list[str]
    answer: str
    reference: str | None
    failed_metric: str
    expected: str
    actual: str
    score: float | None
    threshold: float
    evidence: list[dict[str, Any]]
    failure_types: list[str]
    suggestion: str
    judge_type: str
    warning: str | None
