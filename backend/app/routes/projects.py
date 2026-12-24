"""Tenant-scoped Projects CRUD routes."""

from __future__ import annotations

from fastapi import APIRouter, Depends, Query, Response
from sqlalchemy.ext.asyncio import AsyncSession

from backend.app.core.database import get_db
from backend.app.core.deps import get_current_user, require_writer
from backend.app.models import Project, User
from backend.app.schemas.projects import Page, ProjectCreate, ProjectResponse, ProjectUpdate
from backend.app.services.project_service import (
    create_project,
    delete_project,
    get_project,
    list_projects,
    update_project,
)

router = APIRouter(prefix="/api/projects", tags=["projects"])


def _to_resp(p: Project) -> ProjectResponse:
    return ProjectResponse(
        id=p.id,
        organization_id=p.organization_id,
        name=p.name,
        description=p.description,
        created_by=p.created_by,
        created_at=p.created_at,
        updated_at=p.updated_at,
    )


@router.post("", response_model=ProjectResponse, status_code=201)
async def create(
    payload: ProjectCreate,
    user: User = Depends(require_writer),
    db: AsyncSession = Depends(get_db),
) -> ProjectResponse:
    return _to_resp(await create_project(db, user, payload))


@router.get("", response_model=Page[ProjectResponse])
async def list_all(
    limit: int = Query(50, ge=1, le=200),
    offset: int = Query(0, ge=0),
    user: User = Depends(get_current_user),
    db: AsyncSession = Depends(get_db),
) -> Page[ProjectResponse]:
    items, total = await list_projects(db, user.organization_id, limit=limit, offset=offset)
    return Page(items=[_to_resp(p) for p in items], total=total, limit=limit, offset=offset)


@router.get("/{project_id}", response_model=ProjectResponse)
async def get_one(
    project_id: str,
    user: User = Depends(get_current_user),
    db: AsyncSession = Depends(get_db),
) -> ProjectResponse:
    return _to_resp(await get_project(db, user.organization_id, project_id))


@router.patch("/{project_id}", response_model=ProjectResponse)
async def update_one(
    project_id: str,
    payload: ProjectUpdate,
    user: User = Depends(require_writer),
    db: AsyncSession = Depends(get_db),
) -> ProjectResponse:
    return _to_resp(await update_project(db, user.organization_id, project_id, payload))


@router.delete("/{project_id}", status_code=204)
async def delete_one(
    project_id: str,
    user: User = Depends(require_writer),
    db: AsyncSession = Depends(get_db),
) -> Response:
    await delete_project(db, user.organization_id, project_id)
    return Response(status_code=204)
