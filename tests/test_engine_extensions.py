"""Tests for engine extensions supporting the EvalForge backend."""

from unittest.mock import patch

from evalforge_engine import EvalCase, HTTPTargetAdapter, RunConfig
from evalforge_engine.runner import EvalRunner, FAILURE_SUGGESTIONS, summarize_case_results
from evalforge_engine.targets import ImportedTargetAdapter
from evalforge_engine.contracts import TargetOutput


def test_http_target_adapter_techvault_shape() -> None:
    captured: dict = {}

    def fake_post(url: str, payload: dict, headers: dict, timeout_s: float) -> dict:
        captured["url"] = url
        captured["payload"] = payload
        return {
            "answer": "A Deployment manages Pods and ReplicaSets.",
            "citations": [
                {
                    "document_name": "Deployments _ Kubernetes.pdf",
                    "page_number": 1,
                    "snippet": "A Deployment manages...",
                    "context": "A Deployment manages a set of Pods to run an application workload.",
                    "score": 0.91,
                }
            ],
            "metadata": {
                "latency_ms": 5420.5,
                "token_usage": {"total_tokens": 802, "estimated_cost_usd": 0.0},
                "is_mock": False,
                "llm_provider": "openai_compatible",
            },
        }

    adapter = HTTPTargetAdapter(
        url="http://localhost:8000/api/v1/chat",
        static_payload={
            "strategy": "basic",
            "user_id": "evalforge",
            "role": "it_support",
            "department": "it",
        },
        field_mapping={
            "answer": "answer",
            "sources": "citations.document_name",
            "context": "citations.context",
            "latency_ms": "metadata.latency_ms",
            "tokens": "metadata.token_usage.total_tokens",
            "cost_usd": "metadata.token_usage.estimated_cost_usd",
        },
    )
    case = EvalCase(id="tv-01", question="What does a Deployment manage?")

    with patch("evalforge_engine.targets._post_json", side_effect=fake_post):
        out = adapter.generate(case)

    assert captured["payload"]["strategy"] == "basic"
    assert captured["payload"]["user_id"] == "evalforge"
    assert captured["payload"]["role"] == "it_support"
    assert captured["payload"]["department"] == "it"
    assert out.answer == "A Deployment manages Pods and ReplicaSets."
    assert out.retrieved_sources == ["Deployments _ Kubernetes.pdf"]
    assert out.retrieved_context == [
        "A Deployment manages a set of Pods to run an application workload."
    ]
    assert out.latency_ms == 5420.5
    assert out.tokens == 802
    assert out.cost_usd == 0.0


def test_summarize_case_results_matches_runner() -> None:
    case = EvalCase(
        id="c1",
        question="What is RAG?",
        context=["RAG combines retrieval with generation."],
        reference="RAG combines retrieval with generation.",
        expected_sources=["doc-1"],
    )
    target = ImportedTargetAdapter(
        {
            "c1": TargetOutput(
                case_id="c1",
                answer="RAG combines retrieval with generation.",
                retrieved_sources=["doc-1"],
                retrieved_context=["RAG combines retrieval with generation."],
            )
        }
    )
    runner = EvalRunner()
    case_results = list(runner.iter_run([case], target, ["retrieval"]))
    cfg = RunConfig(
        dataset_path="ds",
        dataset_version="v1",
        target_name="imported",
        metrics=["retrieval"],
    )
    summary = summarize_case_results(cfg, case_results, run_id="run_test_1")
    assert summary.run_id == "run_test_1"
    assert summary.pass_rate == 1.0
    assert summary.aggregates["retrieval"].mean == 1.0
    assert "missing_source" in FAILURE_SUGGESTIONS
