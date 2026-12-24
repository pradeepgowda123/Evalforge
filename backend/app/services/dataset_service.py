"""Dataset upload, immutable versioning, and draft test-case CRUD using evalforge_engine IO."""

from __future__ import annotations

import hashlib
import tempfile
from pathlib import Path
from typing import Any

from evalforge_engine import compute_dataset_version, load_dataset
from sqlalchemy import func, select
from sqlalchemy.ext.asyncio import AsyncSession

from backend.app.core.config import get_settings
from backend.app.core.errors import APIError
from backend.app.models import Dataset, DatasetVersion, TestCase, User
from backend.app.schemas.datasets import TestCaseCreate, TestCaseUpdate
from backend.app.services.project_service import get_project


async def upload_dataset_file(
    db: AsyncSession,
    user: User,
    project_id: str,
    name: str,
    description: str,
    filename: str,
    content: bytes,
    dataset_id: str | None = None,
    is_draft: bool = False,
) -> tuple[Dataset, DatasetVersion, list[dict[str, Any]]]:
    settings = get_settings()
    await get_project(db, user.organization_id, project_id)

    if len(content) == 0:
        raise APIError(400, "empty_file", "Uploaded dataset file is empty")
    if len(content) > settings.max_upload_bytes:
        raise APIError(
            413,
            "file_too_large",
            f"File exceeds max size of {settings.max_upload_bytes} bytes",
        )

    suffix = Path(filename or "dataset.jsonl").suffix.lower()
    if suffix not in {".csv", ".json", ".jsonl"}:
        raise APIError(
            400,
            "unsupported_format",
            f"Unsupported file format '{suffix}'. Allowed: .csv, .json, .jsonl",
        )

    raw_file_hash = hashlib.sha256(content).hexdigest()

    # Reuse evalforge_engine.load_dataset directly via temp file.
    with tempfile.NamedTemporaryFile(suffix=suffix, delete=False) as tmp:
        tmp.write(content)
        tmp_path = Path(tmp.name)

    try:
        try:
            load_result = load_dataset(tmp_path)
        except Exception as exc:
            raise APIError(400, "parse_error", f"Failed to parse dataset file: {exc}") from exc
    finally:
        tmp_path.unlink(missing_ok=True)

    if len(load_result.cases) + len(load_result.errors) > settings.max_dataset_rows:
        raise APIError(
            400,
            "too_many_rows",
            f"Dataset exceeds max row limit ({settings.max_dataset_rows})",
        )

    row_errors = [
        {"row_number": e.row_number, "reason": e.reason, "raw": e.raw}
        for e in load_result.errors
    ]

    if dataset_id:
        dataset = await get_dataset(db, user.organization_id, dataset_id)
    else:
        dataset = Dataset(
            organization_id=user.organization_id,
            project_id=project_id,
            name=name.strip(),
            description=description,
            latest_version_number=0,
        )
        db.add(dataset)
        await db.flush()

    next_ver = dataset.latest_version_number + 1
    dataset.latest_version_number = next_ver

    version = DatasetVersion(
        organization_id=user.organization_id,
        dataset_id=dataset.id,
        version_number=next_ver,
        version_hash=load_result.dataset_version,
        raw_file_hash=raw_file_hash,
        source_filename=Path(filename).name if filename else None,
        row_count=len(load_result.cases),
        validation_errors=row_errors,
        is_draft=is_draft,
        created_by=user.id,
    )
    db.add(version)
    await db.flush()

    for c in load_result.cases:
        db.add(
            TestCase(
                organization_id=user.organization_id,
                dataset_version_id=version.id,
                external_id=c.id,
                question=c.question,
                context=list(c.context),
                reference=c.reference,
                expected_sources=list(c.expected_sources),
                case_metadata=dict(c.metadata),
            )
        )

    await db.commit()
    await db.refresh(dataset)
    await db.refresh(version)
    return dataset, version, row_errors


async def list_datasets(
    db: AsyncSession,
    org_id: str,
    project_id: str | None = None,
    limit: int = 50,
    offset: int = 0,
) -> tuple[list[Dataset], int]:
    conds = [Dataset.organization_id == org_id]
    if project_id:
        conds.append(Dataset.project_id == project_id)
    total = (await db.execute(select(func.count(Dataset.id)).where(*conds))).scalar_one()
    stmt = (
        select(Dataset)
        .where(*conds)
        .order_by(Dataset.created_at.desc())
        .limit(limit)
        .offset(offset)
    )
    return list((await db.execute(stmt)).scalars().all()), int(total)


async def get_dataset(db: AsyncSession, org_id: str, dataset_id: str) -> Dataset:
    ds = (
        await db.execute(
            select(Dataset).where(Dataset.id == dataset_id, Dataset.organization_id == org_id)
        )
    ).scalar_one_or_none()
    if ds is None:
        raise APIError(404, "dataset_not_found", f"Dataset '{dataset_id}' not found")
    return ds


async def get_dataset_version(
    db: AsyncSession, org_id: str, version_id: str
) -> DatasetVersion:
    ver = (
        await db.execute(
            select(DatasetVersion).where(
                DatasetVersion.id == version_id,
                DatasetVersion.organization_id == org_id,
            )
        )
    ).scalar_one_or_none()
    if ver is None:
        raise APIError(404, "dataset_version_not_found", f"DatasetVersion '{version_id}' not found")
    return ver


async def list_dataset_versions(
    db: AsyncSession, org_id: str, dataset_id: str
) -> list[DatasetVersion]:
    await get_dataset(db, org_id, dataset_id)
    stmt = (
        select(DatasetVersion)
        .where(DatasetVersion.dataset_id == dataset_id, DatasetVersion.organization_id == org_id)
        .order_by(DatasetVersion.version_number.desc())
    )
    return list((await db.execute(stmt)).scalars().all())


async def list_test_cases(
    db: AsyncSession,
    org_id: str,
    version_id: str,
    limit: int = 100,
    offset: int = 0,
) -> tuple[list[TestCase], int]:
    await get_dataset_version(db, org_id, version_id)
    total = (
        await db.execute(
            select(func.count(TestCase.id)).where(
                TestCase.dataset_version_id == version_id,
                TestCase.organization_id == org_id,
            )
        )
    ).scalar_one()
    stmt = (
        select(TestCase)
        .where(TestCase.dataset_version_id == version_id, TestCase.organization_id == org_id)
        .order_by(TestCase.created_at.asc())
        .limit(limit)
        .offset(offset)
    )
    return list((await db.execute(stmt)).scalars().all()), int(total)


async def _recompute_draft_version_hash(db: AsyncSession, version: DatasetVersion) -> None:
    cases = list(
        (
            await db.execute(
                select(TestCase).where(TestCase.dataset_version_id == version.id)
            )
        )
        .scalars()
        .all()
    )
    serialized = [
        {
            "id": c.external_id,
            "question": c.question,
            "context": c.context,
            "reference": c.reference,
            "expected_sources": c.expected_sources,
            "metadata": c.case_metadata,
        }
        for c in cases
    ]
    version.row_count = len(serialized)
    version.version_hash = compute_dataset_version(serialized)


async def create_test_case_in_draft(
    db: AsyncSession, org_id: str, version_id: str, payload: TestCaseCreate
) -> TestCase:
    ver = await get_dataset_version(db, org_id, version_id)
    if not ver.is_draft:
        raise APIError(
            409,
            "version_immutable",
            "Cannot modify test cases on a published immutable dataset version. Upload or create a draft version.",
        )
    tc = TestCase(
        organization_id=org_id,
        dataset_version_id=ver.id,
        external_id=payload.external_id.strip(),
        question=payload.question,
        context=list(payload.context),
        reference=payload.reference,
        expected_sources=list(payload.expected_sources),
        case_metadata=dict(payload.metadata),
    )
    db.add(tc)
    await db.flush()
    await _recompute_draft_version_hash(db, ver)
    await db.commit()
    await db.refresh(tc)
    return tc


async def update_test_case_in_draft(
    db: AsyncSession, org_id: str, version_id: str, case_id: str, payload: TestCaseUpdate
) -> TestCase:
    ver = await get_dataset_version(db, org_id, version_id)
    if not ver.is_draft:
        raise APIError(
            409,
            "version_immutable",
            "Cannot modify test cases on a published immutable dataset version.",
        )
    tc = (
        await db.execute(
            select(TestCase).where(
                TestCase.id == case_id,
                TestCase.dataset_version_id == version_id,
                TestCase.organization_id == org_id,
            )
        )
    ).scalar_one_or_none()
    if tc is None:
        raise APIError(404, "test_case_not_found", f"TestCase '{case_id}' not found")
    if payload.question is not None:
        tc.question = payload.question
    if payload.context is not None:
        tc.context = list(payload.context)
    if payload.reference is not None:
        tc.reference = payload.reference
    if payload.expected_sources is not None:
        tc.expected_sources = list(payload.expected_sources)
    if payload.metadata is not None:
        tc.case_metadata = dict(payload.metadata)
    await db.flush()
    await _recompute_draft_version_hash(db, ver)
    await db.commit()
    await db.refresh(tc)
    return tc


async def delete_test_case_in_draft(
    db: AsyncSession, org_id: str, version_id: str, case_id: str
) -> None:
    ver = await get_dataset_version(db, org_id, version_id)
    if not ver.is_draft:
        raise APIError(
            409,
            "version_immutable",
            "Cannot delete test cases from a published immutable dataset version.",
        )
    tc = (
        await db.execute(
            select(TestCase).where(
                TestCase.id == case_id,
                TestCase.dataset_version_id == version_id,
                TestCase.organization_id == org_id,
            )
        )
    ).scalar_one_or_none()
    if tc is None:
        raise APIError(404, "test_case_not_found", f"TestCase '{case_id}' not found")
    await db.delete(tc)
    await db.flush()
    await _recompute_draft_version_hash(db, ver)
    await db.commit()
