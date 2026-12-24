"""Tests for auth, RBAC roles, and strict multi-tenant isolation."""

from __future__ import annotations

import pytest
from httpx import AsyncClient

from backend.tests.conftest import register_and_login


@pytest.mark.asyncio
async def test_register_login_me_and_request_id(client: AsyncClient) -> None:
    headers, user = await register_and_login(client, "alice@orga.example.com", "Org A")
    me_resp = await client.get("/api/auth/me", headers=headers)
    assert me_resp.status_code == 200
    assert me_resp.json()["email"] == "alice@orga.example.com"
    assert "X-Request-ID" in me_resp.headers

    login_resp = await client.post(
        "/api/auth/login",
        json={"email": "alice@orga.example.com", "password": "StrongPass123!"},
    )
    assert login_resp.status_code == 200
    assert login_resp.json()["user"]["id"] == user["id"]

    bad_login = await client.post(
        "/api/auth/login",
        json={"email": "alice@orga.example.com", "password": "WrongPassword!"},
    )
    assert bad_login.status_code == 401


@pytest.mark.asyncio
async def test_viewer_cannot_write_projects(client: AsyncClient) -> None:
    headers, _user = await register_and_login(client, "viewer@orgv.example.com", "Org V", role="viewer")
    resp = await client.post("/api/projects", headers=headers, json={"name": "Nope"})
    assert resp.status_code == 403
    assert resp.json()["error"]["code"] == "forbidden"


@pytest.mark.asyncio
async def test_org_a_cannot_access_org_b_resources(client: AsyncClient) -> None:
    headers_a, _ = await register_and_login(client, "a@orga.example.com", "Org A")
    headers_b, _ = await register_and_login(client, "b@orgb.example.com", "Org B")

    proj_b = (
        await client.post("/api/projects", headers=headers_b, json={"name": "Secret B"})
    ).json()
    proj_b_id = proj_b["id"]

    # Org A cannot see Org B's project in list or by ID.
    list_a = (await client.get("/api/projects", headers=headers_a)).json()
    assert all(p["id"] != proj_b_id for p in list_a["items"])

    get_b_from_a = await client.get(f"/api/projects/{proj_b_id}", headers=headers_a)
    assert get_b_from_a.status_code == 404

    del_b_from_a = await client.delete(f"/api/projects/{proj_b_id}", headers=headers_a)
    assert del_b_from_a.status_code == 404


def test_production_settings_fail_fast_on_missing_or_default_secrets() -> None:
    from pydantic import ValidationError
    from backend.app.core.config import Settings

    with pytest.raises(ValidationError, match="JWT_SECRET_KEY"):
        Settings(
            _env_file=None,
            app_env="production",
            jwt_secret_key="",
            database_url="postgresql+asyncpg://prod:strongpass@db:5432/evalforge",
        )

    with pytest.raises(ValidationError, match="DATABASE_URL"):
        Settings(
            _env_file=None,
            app_env="production",
            jwt_secret_key="a-very-strong-production-secret-key-at-least-32-chars",
            database_url="postgresql+asyncpg://evalforge:evalforge@db:5432/evalforge",
        )
