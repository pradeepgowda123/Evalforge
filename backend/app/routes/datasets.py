"""Datasets upload, versions, and draft test-case CRUD routes."""

from __future__ import annotations

from fastapi import APIRouter, Depends, File, Form, Query, Response, UploadFile
from sqlalchemy.ext.asyncio import AsyncSession

from backend.app.core.database import get_db
from backend.app.core.deps import get_current_user, require_writer
from backend.app.models import Dataset, DatasetVersion, TestCase, User
from backend.app.schemas.datasets import (
    DatasetResponse,
    DatasetUploadResponse,
    DatasetVersionResponse,
    RowErrorSchema,
    TestCaseCreate,
    TestCaseResponse,
    TestCaseUpdate,
)
from backend.app.schemas.projects import Page
from backend.app.services.dataset_service import (
    create_test_case_in_draft,
    delete_test_case_in_draft,
    get_dataset,
    list_dataset_versions,
    list_datasets,
    list_test_cases,
    update_test_case_in_draft,
    upload_dataset_file,
)

router = APIRouter(prefix="/api/datasets", tags=["datasets"])


def _ds_resp(d: Dataset) -> DatasetResponse:
    return DatasetResponse(
        id=d.id,
        organization_id=d.organization_id,
        project_id=d.project_id,
        name=d.name,
        description=d.description,
        latest_version_number=d.latest_version_number,
        created_at=d.created_at,
        updated_at=d.updated_at,
    )


def _ver_resp(v: DatasetVersion) -> DatasetVersionResponse:
    return DatasetVersionResponse(
        id=v.id,
        dataset_id=v.dataset_id,
        version_number=v.version_number,
        version_hash=v.version_hash,
        raw_file_hash=v.raw_file_hash,
        source_filename=v.source_filename,
        row_count=v.row_count,
        validation_errors=list(v.validation_errors or []),
        is_draft=v.is_draft,
        created_at=v.created_at,
    )


def _tc_resp(tc: TestCase) -> TestCaseResponse:
    return TestCaseResponse(
        id=tc.id,
        dataset_version_id=tc.dataset_version_id,
        external_id=tc.external_id,
        question=tc.question,
        context=list(tc.context or []),
        reference=tc.reference,
        expected_sources=list(tc.expected_sources or []),
        metadata=dict(tc.case_metadata or {}),
        created_at=tc.created_at,
    )


@router.post("/upload", response_model=DatasetUploadResponse, status_code=201)
async def upload(
    project_id: str = Form(...),
    name: str = Form(...),
    description: str = Form(""),
    dataset_id: str | None = Form(None),
    is_draft: bool = Form(False),
    file: UploadFile = File(...),
    user: User = Depends(require_writer),
    db: AsyncSession = Depends(get_db),
) -> DatasetUploadResponse:
    content = await file.read()
    ds, ver, row_errors = await upload_dataset_file(
        db=db,
        user=user,
        project_id=project_id,
        name=name,
        description=description,
        filename=file.filename or "dataset.jsonl",
        content=content,
        dataset_id=dataset_id,
        is_draft=is_draft,
    )
    return DatasetUploadResponse(
        dataset=_ds_resp(ds),
        version=_ver_resp(ver),
        accepted_rows=ver.row_count,
        rejected_rows=len(row_errors),
        errors=[RowErrorSchema(**e) for e in row_errors],
    )


@router.get("", response_model=Page[DatasetResponse])
async def list_all(
    project_id: str | None = Query(None),
    limit: int = Query(50, ge=1, le=200),
    offset: int = Query(0, ge=0),
    user: User = Depends(get_current_user),
    db: AsyncSession = Depends(get_db),
) -> Page[DatasetResponse]:
    items, total = await list_datasets(
        db, user.organization_id, project_id=project_id, limit=limit, offset=offset
    )
    return Page(items=[_ds_resp(d) for d in items], total=total, limit=limit, offset=offset)


@router.get("/{dataset_id}", response_model=DatasetResponse)
async def get_one(
    dataset_id: str,
    user: User = Depends(get_current_user),
    db: AsyncSession = Depends(get_db),
) -> DatasetResponse:
    return _ds_resp(await get_dataset(db, user.organization_id, dataset_id))


@router.get("/{dataset_id}/versions", response_model=list[DatasetVersionResponse])
async def versions(
    dataset_id: str,
    user: User = Depends(get_current_user),
    db: AsyncSession = Depends(get_db),
) -> list[DatasetVersionResponse]:
    items = await list_dataset_versions(db, user.organization_id, dataset_id)
    return [_ver_resp(v) for v in items]


@router.get("/versions/{version_id}/test-cases", response_model=Page[TestCaseResponse])
async def test_cases(
    version_id: str,
    limit: int = Query(100, ge=1, le=500),
    offset: int = Query(0, ge=0),
    user: User = Depends(get_current_user),
    db: AsyncSession = Depends(get_db),
) -> Page[TestCaseResponse]:
    items, total = await list_test_cases(
        db, user.organization_id, version_id, limit=limit, offset=offset
    )
    return Page(items=[_tc_resp(t) for t in items], total=total, limit=limit, offset=offset)


@router.post("/versions/{version_id}/test-cases", response_model=TestCaseResponse, status_code=201)
async def add_test_case(
    version_id: str,
    payload: TestCaseCreate,
    user: User = Depends(require_writer),
    db: AsyncSession = Depends(get_db),
) -> TestCaseResponse:
    return _tc_resp(await create_test_case_in_draft(db, user.organization_id, version_id, payload))


@router.patch("/versions/{version_id}/test-cases/{case_id}", response_model=TestCaseResponse)
async def edit_test_case(
    version_id: str,
    case_id: str,
    payload: TestCaseUpdate,
    user: User = Depends(require_writer),
    db: AsyncSession = Depends(get_db),
) -> TestCaseResponse:
    return _tc_resp(
        await update_test_case_in_draft(db, user.organization_id, version_id, case_id, payload)
    )


@router.delete("/versions/{version_id}/test-cases/{case_id}", status_code=204)
async def remove_test_case(
    version_id: str,
    case_id: str,
    user: User = Depends(require_writer),
    db: AsyncSession = Depends(get_db),
) -> Response:
    await delete_test_case_in_draft(db, user.organization_id, version_id, case_id)
    return Response(status_code=204)
