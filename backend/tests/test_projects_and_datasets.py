"""Tests for Projects CRUD, Dataset upload validation, immutable vs draft versions, presets."""

from __future__ import annotations

import pytest
from httpx import AsyncClient

from backend.tests.conftest import register_and_login


@pytest.mark.asyncio
async def test_projects_crud_and_techvault_preset(client: AsyncClient) -> None:
    headers, _ = await register_and_login(client, "p@org.example.com", "Proj Org")

    created = await client.post(
        "/api/projects", headers=headers, json={"name": "TechVault", "description": "K8s RAG"}
    )
    assert created.status_code == 201
    pid = created.json()["id"]

    patched = await client.patch(
        f"/api/projects/{pid}", headers=headers, json={"description": "Updated"}
    )
    assert patched.status_code == 200
    assert patched.json()["description"] == "Updated"

    preset = await client.get("/api/presets/techvault")
    assert preset.status_code == 200
    assert preset.json()["endpoint_url"] == "http://localhost:8001/api/v1/chat"
    assert preset.json()["field_mapping"]["context"] == "citations.context"
    assert preset.json()["field_mapping"]["sources"] == "citations.document_name"


@pytest.mark.asyncio
async def test_malformed_upload_returns_per_row_errors_not_500(client: AsyncClient) -> None:
    headers, _ = await register_and_login(client, "d@org.example.com", "Data Org")
    pid = (await client.post("/api/projects", headers=headers, json={"name": "DS"})).json()["id"]

    bad_jsonl = "\n".join(
        [
            '{"id": "ok-1", "question": "What is K8s?", "context": ["K8s orchestrates containers."], "reference": "Container orchestrator.", "expected_sources": ["doc1"]}',
            '{not valid json',
            '{"id": "", "question": "Missing ID"}',
            '{"id": "ok-1", "question": "Duplicate ID"}',
            '{"id": "ok-2", "question": "What is a Pod?", "context": ["Smallest deployable unit."], "reference": "Smallest unit."}',
        ]
    ).encode("utf-8")

    resp = await client.post(
        "/api/datasets/upload",
        headers=headers,
        data={"project_id": pid, "name": "mixed_ds", "is_draft": "false"},
        files={"file": ("mixed.jsonl", bad_jsonl, "application/jsonl")},
    )
    assert resp.status_code == 201, resp.text
    body = resp.json()
    assert body["accepted_rows"] == 2
    assert body["rejected_rows"] == 3
    assert len(body["errors"]) == 3
    assert body["version"]["raw_file_hash"]

    # Published version is immutable -> cannot mutate test cases
    ver_id = body["version"]["id"]
    imm = await client.post(
        f"/api/datasets/versions/{ver_id}/test-cases",
        headers=headers,
        json={"external_id": "new-1", "question": "Should fail?"},
    )
    assert imm.status_code == 409
    assert imm.json()["error"]["code"] == "version_immutable"


@pytest.mark.asyncio
async def test_draft_version_allows_test_case_crud(client: AsyncClient) -> None:
    headers, _ = await register_and_login(client, "draft@org.example.com", "Draft Org")
    pid = (await client.post("/api/projects", headers=headers, json={"name": "Draft"})).json()["id"]

    seed_jsonl = (
        '{"id": "c1", "question": "Initial Q?", "context": ["ctx"], "reference": "ref"}\n'
    ).encode("utf-8")
    up = await client.post(
        "/api/datasets/upload",
        headers=headers,
        data={"project_id": pid, "name": "draft_ds", "is_draft": "true"},
        files={"file": ("draft.jsonl", seed_jsonl, "application/jsonl")},
    )
    assert up.status_code == 201
    ver_id = up.json()["version"]["id"]

    add = await client.post(
        f"/api/datasets/versions/{ver_id}/test-cases",
        headers=headers,
        json={"external_id": "c2", "question": "Second Q?"},
    )
    assert add.status_code == 201
    tc_id = add.json()["id"]

    upd = await client.patch(
        f"/api/datasets/versions/{ver_id}/test-cases/{tc_id}",
        headers=headers,
        json={"question": "Second Q updated?"},
    )
    assert upd.status_code == 200
    assert upd.json()["question"] == "Second Q updated?"

    deleted = await client.delete(
        f"/api/datasets/versions/{ver_id}/test-cases/{tc_id}",
        headers=headers,
    )
    assert deleted.status_code == 204
