"""Tests for run comparison, baseline setting, regression alerts, and seed idempotency."""

from __future__ import annotations

import pytest
from httpx import AsyncClient

from backend.app.services.seed import run_seed
from backend.tests.conftest import register_and_login


@pytest.mark.asyncio
async def test_compare_runs_creates_regression_alert(client: AsyncClient) -> None:
    headers, _ = await register_and_login(client, "exp@org.example.com", "Exp Org")
    pid = (await client.post("/api/projects", headers=headers, json={"name": "Exp"})).json()["id"]

    ds_content = "\n".join(
        [
            '{"id": "q1", "question": "What is RAG?", "context": ["RAG uses retrieval."], "reference": "RAG uses retrieval.", "expected_sources": ["doc-1"]}',
            '{"id": "q2", "question": "What is BM25?", "context": ["BM25 is keyword search."], "reference": "Keyword search.", "expected_sources": ["doc-2"]}',
        ]
    ).encode("utf-8")
    up = await client.post(
        "/api/datasets/upload",
        headers=headers,
        data={"project_id": pid, "name": "cmp_ds"},
        files={"file": ("cmp.jsonl", ds_content, "application/jsonl")},
    )
    ver_id = up.json()["version"]["id"]

    # Baseline: both sources retrieved (retrieval=1.0)
    base_resp = await client.post(
        "/api/evaluations",
        headers=headers,
        json={
            "project_id": pid,
            "dataset_version_id": ver_id,
            "name": "baseline",
            "metrics": ["retrieval"],
            "judge": {"judge_type": "mock"},
            "imported_outputs": [
                {"case_id": "q1", "answer": "RAG uses retrieval.", "retrieved_sources": ["doc-1"]},
                {"case_id": "q2", "answer": "Keyword search.", "retrieved_sources": ["doc-2"]},
            ],
        },
    )
    base_id = base_resp.json()["id"]

    # Mark baseline
    mark = await client.post(f"/api/evaluations/{base_id}/baseline", headers=headers)
    assert mark.status_code == 200
    assert mark.json()["is_baseline"] is True

    # Candidate: misses doc-2 (retrieval=0.5 -> regression!)
    cand_resp = await client.post(
        "/api/evaluations",
        headers=headers,
        json={
            "project_id": pid,
            "dataset_version_id": ver_id,
            "name": "candidate",
            "metrics": ["retrieval"],
            "judge": {"judge_type": "mock"},
            "imported_outputs": [
                {"case_id": "q1", "answer": "RAG uses retrieval.", "retrieved_sources": ["doc-1"]},
                {"case_id": "q2", "answer": "Keyword search.", "retrieved_sources": ["wrong-doc"]},
            ],
        },
    )
    cand_id = cand_resp.json()["id"]

    cmp_resp = await client.post(
        "/api/experiments/compare",
        headers=headers,
        json={
            "project_id": pid,
            "baseline_run_id": base_id,
            "candidate_run_id": cand_id,
            "name": "retrieval-regression-check",
            "tolerance": 0.02,
            "create_alerts_on_regression": True,
        },
    )
    assert cmp_resp.status_code == 201, cmp_resp.text
    exp = cmp_resp.json()
    assert exp["passed"] is False
    assert "retrieval" in exp["comparison"]["dropped_metrics"]
    assert exp["judge_warning"] is not None

    alerts = await client.get(f"/api/alerts?project_id={pid}", headers=headers)
    assert alerts.status_code == 200
    assert len(alerts.json()) == 1
    assert alerts.json()[0]["alert_type"] == "regression"


@pytest.mark.asyncio
async def test_seed_is_idempotent_and_demo_user_can_login(client: AsyncClient) -> None:
    first = await run_seed()
    assert first["status"] == "seeded"
    assert first["user_email"] == "demo@evalforge.dev"
    second = await run_seed()
    assert second["status"] == "already_seeded"

    login = await client.post(
        "/api/auth/login",
        json={"email": "demo@evalforge.dev", "password": "demo-password-change-me"},
    )
    assert login.status_code == 200, login.text
    assert login.json()["user"]["email"] == "demo@evalforge.dev"
    assert login.json()["access_token"]
