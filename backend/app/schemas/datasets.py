"""Dataset, version, and test-case schemas."""

from __future__ import annotations

from datetime import datetime
from typing import Any

from pydantic import BaseModel, Field


class RowErrorSchema(BaseModel):
    row_number: int
    reason: str
    raw: Any = None


class TestCaseCreate(BaseModel):
    external_id: str = Field(min_length=1, max_length=128)
    question: str = Field(min_length=1)
    context: list[str] = Field(default_factory=list)
    reference: str | None = None
    expected_sources: list[str] = Field(default_factory=list)
    metadata: dict[str, Any] = Field(default_factory=dict)


class TestCaseUpdate(BaseModel):
    question: str | None = Field(default=None, min_length=1)
    context: list[str] | None = None
    reference: str | None = None
    expected_sources: list[str] | None = None
    metadata: dict[str, Any] | None = None


class TestCaseResponse(BaseModel):
    id: str
    dataset_version_id: str
    external_id: str
    question: str
    context: list[str]
    reference: str | None
    expected_sources: list[str]
    metadata: dict[str, Any]
    created_at: datetime


class DatasetVersionResponse(BaseModel):
    id: str
    dataset_id: str
    version_number: int
    version_hash: str
    raw_file_hash: str | None
    source_filename: str | None
    row_count: int
    validation_errors: list[dict[str, Any]]
    is_draft: bool
    created_at: datetime


class DatasetResponse(BaseModel):
    id: str
    organization_id: str
    project_id: str
    name: str
    description: str
    latest_version_number: int
    created_at: datetime
    updated_at: datetime


class DatasetUploadResponse(BaseModel):
    dataset: DatasetResponse
    version: DatasetVersionResponse
    accepted_rows: int
    rejected_rows: int
    errors: list[RowErrorSchema]
