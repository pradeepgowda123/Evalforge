"""Model configs, versioned prompts, and evaluation configs schemas."""

from __future__ import annotations

from datetime import datetime
from typing import Any, Literal

from pydantic import BaseModel, Field


class ModelConfigCreate(BaseModel):
    project_id: str | None = None
    name: str = Field(min_length=1, max_length=200)
    target_type: Literal["imported", "llm", "http"]
    provider: str | None = None  # openai | gemini | ollama | http
    model_name: str | None = None
    endpoint_url: str | None = None
    headers: dict[str, str] | None = None
    api_key: str | None = None
    config_json: dict[str, Any] = Field(default_factory=dict)


class ModelConfigResponse(BaseModel):
    id: str
    organization_id: str
    project_id: str | None
    name: str
    target_type: str
    provider: str | None
    model_name: str | None
    endpoint_url: str | None
    has_api_key: bool
    has_headers: bool
    config_json: dict[str, Any]
    created_at: datetime
    updated_at: datetime


class PromptCreate(BaseModel):
    project_id: str
    name: str = Field(min_length=1, max_length=200)
    template: str = Field(min_length=1)


class PromptResponse(BaseModel):
    id: str
    organization_id: str
    project_id: str
    name: str
    version: int
    template: str
    created_at: datetime


class EvaluationConfigCreate(BaseModel):
    project_id: str
    name: str = Field(min_length=1, max_length=200)
    metrics: list[str] = Field(min_length=1)
    metric_thresholds: dict[str, float] = Field(default_factory=dict)
    judge_type: Literal["mock", "ollama", "openai", "gemini"] = "mock"
    judge_model: str | None = None
    judge_host: str | None = None
    judge_prompt_version: str = "v1"


class EvaluationConfigResponse(BaseModel):
    id: str
    organization_id: str
    project_id: str
    name: str
    metrics: list[str]
    metric_thresholds: dict[str, float]
    judge_type: str
    judge_model: str | None
    judge_host: str | None
    judge_prompt_version: str
    created_at: datetime
