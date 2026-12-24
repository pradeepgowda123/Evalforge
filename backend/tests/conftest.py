"""Shared pytest fixtures for EvalForge backend integration tests."""

from __future__ import annotations

import os
from pathlib import Path
from typing import AsyncIterator

import pytest
import pytest_asyncio
from httpx import ASGITransport, AsyncClient

from backend.app.core.config import get_settings
from backend.app.core.database import Base, get_engine, reset_engine


@pytest_asyncio.fixture()
async def client(tmp_path: Path) -> AsyncIterator[AsyncClient]:
    db_file = tmp_path / "test_evalforge.db"
    os.environ["DATABASE_URL"] = f"sqlite+aiosqlite:///{db_file.as_posix()}"
    os.environ["CELERY_TASK_ALWAYS_EAGER"] = "true"
    os.environ["JWT_SECRET_KEY"] = "test-secret-key-for-evalforge-backend-tests-123456"
    os.environ["BUDGET_MAX_CASES"] = "20"
    os.environ["DEMO_MAX_CASES"] = "5"
    os.environ["BUDGET_MAX_ESTIMATED_JUDGE_SECONDS"] = "600"

    get_settings.cache_clear()
    reset_engine()

    engine = get_engine()
    async with engine.begin() as conn:
        await conn.run_sync(Base.metadata.create_all)

    from backend.app.main import create_app

    app = create_app()
    transport = ASGITransport(app=app)
    try:
        async with AsyncClient(transport=transport, base_url="http://test") as ac:
            yield ac
    finally:
        await engine.dispose()
        reset_engine()
        get_settings.cache_clear()


async def register_and_login(
    client: AsyncClient,
    email: str,
    org_name: str,
    password: str = "StrongPass123!",
    role: str = "admin",
) -> tuple[dict[str, str], dict]:
    resp = await client.post(
        "/api/auth/register",
        json={
            "email": email,
            "password": password,
            "full_name": f"User {email}",
            "organization_name": org_name,
            "role": role,
        },
    )
    assert resp.status_code == 201, resp.text
    data = resp.json()
    headers = {"Authorization": f"Bearer {data['access_token']}"}
    return headers, data["user"]
