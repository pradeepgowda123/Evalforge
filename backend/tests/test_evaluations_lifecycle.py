"""Tests for evaluation run lifecycle, SSE, evidence, failures, cancel, budget guard, secrets."""

from __future__ import annotations

import json
import pytest
from httpx import AsyncClient

from backend.app.core.config import get_settings
from backend.tests.conftest import register_and_login


@pytest.mark.asyncio
async def test_health_and_metrics_endpoints(client: AsyncClient) -> None:
    assert (await client.get("/health")).status_code == 200
    assert (await client.get("/health/db")).status_code == 200
    m = await client.get("/api/metrics")
    assert m.status_code == 200
    names = {item["name"] for item in m.json()["items"]}
    assert {"faithfulness", "answer_correctness", "answer_relevancy", "retrieval"}.issubset(names)


@pytest.mark.asyncio
async def test_model_config_encrypts_and_never_returns_api_key(client: AsyncClient) -> None:
    headers, _ = await register_and_login(client, "sec@org.example.com", "Sec Org")
    resp = await client.post(
        "/api/model-configs",
        headers=headers,
        json={
            "name": "Secret Target",
            "target_type": "http",
            "provider": "http",
            "endpoint_url": "http://localhost:8000/api/v1/chat",
            "api_key": "super-secret-bearer-token",
            "headers": {"X-Custom": "val"},
        },
    )
    assert resp.status_code == 201
    text = resp.text
    assert "super-secret-bearer-token" not in text
    assert resp.json()["has_api_key"] is True
    assert resp.json()["has_headers"] is True


@pytest.mark.asyncio
async def test_full_run_lifecycle_sse_evidence_failures(client: AsyncClient) -> None:
    headers, _ = await register_and_login(client, "run@org.example.com", "Run Org")
    pid = (await client.post("/api/projects", headers=headers, json={"name": "Eval"})).json()["id"]

    ds_content = "\n".join(
        [
            '{"id": "q1", "question": "What is RAG?", "context": ["RAG combines retrieval with generation."], "reference": "RAG combines retrieval with generation.", "expected_sources": ["doc-rag"]}',
            '{"id": "q2", "question": "When was Transformer introduced?", "context": ["The Transformer architecture was introduced in 2017."], "reference": "2017.", "expected_sources": ["doc-tx"]}',
        ]
    ).encode("utf-8")
    up = await client.post(
        "/api/datasets/upload",
        headers=headers,
        data={"project_id": pid, "name": "rag_ds"},
        files={"file": ("rag.jsonl", ds_content, "application/jsonl")},
    )
    ver_id = up.json()["version"]["id"]

    imported_outputs = [
        {
            "case_id": "q1",
            "answer": "RAG combines retrieval with generation.",
            "retrieved_sources": ["doc-rag"],
            "retrieved_context": ["RAG combines retrieval with generation."],
            "latency_ms": 120.0,
        },
        {
            "case_id": "q2",
            "answer": "The Transformer was introduced in 2020.",
            "retrieved_sources": ["wrong-doc"],
            "retrieved_context": ["The Transformer architecture was introduced in 2017."],
            "latency_ms": 150.0,
        },
    ]

    run_resp = await client.post(
        "/api/evaluations",
        headers=headers,
        json={
            "project_id": pid,
            "dataset_version_id": ver_id,
            "name": "mock-run-1",
            "metrics": ["faithfulness", "answer_correctness", "retrieval"],
            "judge": {"judge_type": "mock"},
            "imported_outputs": imported_outputs,
        },
    )
    assert run_resp.status_code == 202, run_resp.text
    run = run_resp.json()
    run_id = run["id"]
    assert run["status"] == "completed"
    assert run["completed_cases"] == 2
    assert run["total_cases"] == 2
    assert run["judge_type"] == "mock"
    assert run["warning"] is not None and "judge_type=mock" in run["warning"]

    # SSE stream returns terminal event
    sse = await client.get(f"/api/evaluations/{run_id}/events", headers=headers)
    assert sse.status_code == 200
    assert "text/event-stream" in sse.headers["content-type"]
    first_data = json.loads(sse.text.splitlines()[0].removeprefix("data: "))
    assert first_data["status"] == "completed"
    assert first_data["judge_type"] == "mock"

    # Results contain evidence
    res = await client.get(f"/api/evaluations/{run_id}/results", headers=headers)
    assert res.status_code == 200
    assert res.json()["total"] == 2
    assert any(
        len(m["evidence"]) > 0
        for item in res.json()["items"]
        for m in item["metrics"]
    )

    # Failure analysis includes missing_source for q2
    failures = await client.get(f"/api/evaluations/{run_id}/failures", headers=headers)
    assert failures.status_code == 200
    assert any(f["case_external_id"] == "q2" and f["failed_metric"] == "retrieval" for f in failures.json())


@pytest.mark.asyncio
async def test_budget_guard_rejects_oversized_and_slow_runs(client: AsyncClient) -> None:
    headers, _ = await register_and_login(client, "bud@org.example.com", "Budget Org")
    pid = (await client.post("/api/projects", headers=headers, json={"name": "Budget"})).json()["id"]

    lines = [
        json.dumps({"id": f"c{i}", "question": f"Q{i}?", "context": ["ctx"], "reference": "ref"})
        for i in range(6)
    ]
    up = await client.post(
        "/api/datasets/upload",
        headers=headers,
        data={"project_id": pid, "name": "ds6"},
        files={"file": ("ds6.jsonl", "\n".join(lines).encode("utf-8"), "application/jsonl")},
    )
    ver_id = up.json()["version"]["id"]

    # Demo cap is 5 cases -> 6 must fail with budget_exceeded
    demo_resp = await client.post(
        "/api/evaluations",
        headers=headers,
        json={
            "project_id": pid,
            "dataset_version_id": ver_id,
            "metrics": ["faithfulness"],
            "judge": {"judge_type": "mock"},
            "is_demo": True,
        },
    )
    assert demo_resp.status_code == 400
    assert demo_resp.json()["error"]["code"] == "budget_exceeded"

    # Slow Ollama CPU judge: 6 cases * 3 judge metrics * 45s = 810s > 600s cap
    slow_resp = await client.post(
        "/api/evaluations",
        headers=headers,
        json={
            "project_id": pid,
            "dataset_version_id": ver_id,
            "metrics": ["faithfulness", "answer_correctness", "answer_relevancy"],
            "judge": {"judge_type": "ollama", "judge_model": "qwen2.5:7b"},
        },
    )
    assert slow_resp.status_code == 400
    assert slow_resp.json()["error"]["code"] == "budget_exceeded"


@pytest.mark.asyncio
async def test_cancel_queued_run(client: AsyncClient, monkeypatch) -> None:
    headers, _ = await register_and_login(client, "can@org.example.com", "Cancel Org")
    pid = (await client.post("/api/projects", headers=headers, json={"name": "Cancel"})).json()["id"]

    ds_content = b'{"id": "c1", "question": "Q?", "context": ["ctx"], "reference": "ref"}\n'
    up = await client.post(
        "/api/datasets/upload",
        headers=headers,
        data={"project_id": pid, "name": "cancel_ds"},
        files={"file": ("c.jsonl", ds_content, "application/jsonl")},
    )
    ver_id = up.json()["version"]["id"]

    # Switch to non-eager with a fake Celery .delay() so the run stays queued for cancel test
    settings = get_settings()
    monkeypatch.setattr(settings, "celery_task_always_eager", False)

    class _DummyAsyncResult:
        id = "fake-task-123"

    from backend.app.worker import tasks

    monkeypatch.setattr(tasks.execute_evaluation_run_task, "delay", lambda _rid: _DummyAsyncResult())

    created = await client.post(
        "/api/evaluations",
        headers=headers,
        json={
            "project_id": pid,
            "dataset_version_id": ver_id,
            "metrics": ["retrieval"],
            "judge": {"judge_type": "mock"},
        },
    )
    assert created.status_code == 202
    run_id = created.json()["id"]
    assert created.json()["status"] == "queued"

    cancelled = await client.post(f"/api/evaluations/{run_id}/cancel", headers=headers)
    assert cancelled.status_code == 200
    assert cancelled.json()["status"] == "cancelled"
    assert cancelled.json()["cancel_requested"] is True
