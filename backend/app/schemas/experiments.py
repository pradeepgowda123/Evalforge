"""Experiment, comparison, baseline, and alert schemas."""

from __future__ import annotations

from datetime import datetime
from typing import Any

from pydantic import BaseModel, Field


class CompareRequest(BaseModel):
    project_id: str
    baseline_run_id: str
    candidate_run_id: str
    name: str = Field(default="comparison", max_length=200)
    description: str = Field(default="", max_length=2000)
    tolerance: float = Field(default=0.02, ge=0.0, le=1.0)
    strict: bool = False
    create_alerts_on_regression: bool = True


class ExperimentResponse(BaseModel):
    id: str
    organization_id: str
    project_id: str
    name: str
    description: str
    baseline_run_id: str | None
    candidate_run_id: str | None
    comparison: dict[str, Any]
    passed: bool | None
    judge_warning: str | None = None
    created_at: datetime


class AlertResponse(BaseModel):
    id: str
    organization_id: str
    project_id: str
    run_id: str | None
    experiment_id: str | None
    severity: str
    alert_type: str
    message: str
    details: dict[str, Any]
    acknowledged: bool
    created_at: datetime
