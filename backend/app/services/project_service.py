"""Tenant-scoped Projects CRUD service."""

from __future__ import annotations

from sqlalchemy import func, select
from sqlalchemy.ext.asyncio import AsyncSession

from backend.app.core.errors import APIError
from backend.app.models import Project, User
from backend.app.schemas.projects import ProjectCreate, ProjectUpdate


async def create_project(db: AsyncSession, user: User, payload: ProjectCreate) -> Project:
    proj = Project(
        organization_id=user.organization_id,
        name=payload.name.strip(),
        description=payload.description,
        created_by=user.id,
    )
    db.add(proj)
    await db.commit()
    await db.refresh(proj)
    return proj


async def list_projects(
    db: AsyncSession,
    org_id: str,
    limit: int = 50,
    offset: int = 0,
) -> tuple[list[Project], int]:
    total = (
        await db.execute(select(func.count(Project.id)).where(Project.organization_id == org_id))
    ).scalar_one()
    stmt = (
        select(Project)
        .where(Project.organization_id == org_id)
        .order_by(Project.created_at.desc())
        .limit(limit)
        .offset(offset)
    )
    items = list((await db.execute(stmt)).scalars().all())
    return items, int(total)


async def get_project(db: AsyncSession, org_id: str, project_id: str) -> Project:
    proj = (
        await db.execute(
            select(Project).where(Project.id == project_id, Project.organization_id == org_id)
        )
    ).scalar_one_or_none()
    if proj is None:
        raise APIError(404, "project_not_found", f"Project '{project_id}' not found")
    return proj


async def update_project(
    db: AsyncSession, org_id: str, project_id: str, payload: ProjectUpdate
) -> Project:
    proj = await get_project(db, org_id, project_id)
    if payload.name is not None:
        proj.name = payload.name.strip()
    if payload.description is not None:
        proj.description = payload.description
    await db.commit()
    await db.refresh(proj)
    return proj


async def delete_project(db: AsyncSession, org_id: str, project_id: str) -> None:
    proj = await get_project(db, org_id, project_id)
    await db.delete(proj)
    await db.commit()
