"""Tests for EvalRunner (sequential, concurrent, streaming, failure grouping) and TargetAdapters."""

from __future__ import annotations

import json
import threading
from http.server import BaseHTTPRequestHandler, HTTPServer

from evalforge_engine.contracts import EvalCase, TargetOutput
from evalforge_engine.judge import MockJudge
from evalforge_engine.runner import EvalRunner
from evalforge_engine.targets import HTTPTargetAdapter, ImportedTargetAdapter, LLMTargetAdapter


def test_runner_sequential_concurrent_and_streaming() -> None:
    cases = [
        EvalCase(
            id="c1",
            question="What is RAG?",
            context=["RAG combines information retrieval with text generation."],
            expected_sources=["doc1"],
        ),
        EvalCase(
            id="c2",
            question="What is RAG?",
            context=["RAG combines information retrieval with text generation."],
            expected_sources=["doc2"],
        ),
    ]
    outputs = {
        "c1": TargetOutput(
            case_id="c1",
            answer="RAG combines information retrieval with text generation.",
            retrieved_sources=["doc1"],
            retrieved_context=cases[0].context,
        ),
        "c2": TargetOutput(
            case_id="c2",
            answer="RAG combines retrieval and generation. It always guarantees correct answers.",
            retrieved_sources=["doc-wrong"],
            retrieved_context=cases[1].context,
        ),
    }
    target = ImportedTargetAdapter(outputs)
    streamed: list[str] = []

    runner_seq = EvalRunner(judge=MockJudge(), concurrency=1)
    run_seq = runner_seq.run(
        cases,
        target,
        ["faithfulness", "retrieval"],
        on_case_complete=lambda cr: streamed.append(cr.case_id),
    )
    assert streamed == ["c1", "c2"]
    assert run_seq.pass_rate == 0.5
    assert run_seq.aggregates["faithfulness"].mean == 0.75
    assert run_seq.aggregates["retrieval"].mean == 0.5
    failure_types = {fg.failure_type for fg in run_seq.failures}
    assert "unsupported_claim" in failure_types
    assert "missing_source" in failure_types

    # Bounded concurrency produces identical deterministic aggregates
    runner_par = EvalRunner(judge=MockJudge(), concurrency=2)
    run_par = runner_par.run(cases, target, ["faithfulness", "retrieval"])
    assert run_par.aggregates["faithfulness"].mean == run_seq.aggregates["faithfulness"].mean
    assert run_par.aggregates["retrieval"].mean == run_seq.aggregates["retrieval"].mean


def test_http_target_adapter_and_error_isolation() -> None:
    class Handler(BaseHTTPRequestHandler):
        def do_POST(self) -> None:  # noqa: N802
            length = int(self.headers.get("Content-Length", "0"))
            body = json.loads(self.rfile.read(length).decode("utf-8"))
            if body["case_id"] == "fail-case":
                self.send_response(500)
                self.end_headers()
                self.wfile.write(b"internal error")
                return
            self.send_response(200)
            self.send_header("Content-Type", "application/json")
            self.end_headers()
            self.wfile.write(
                json.dumps(
                    {
                        "data": {
                            "reply": "RAG combines information retrieval with text generation.",
                            "docs": ["doc1"],
                            "chunks": ["RAG combines information retrieval with text generation."],
                            "trace": "tr-xyz",
                        }
                    }
                ).encode("utf-8")
            )

        def log_message(self, format: str, *args: object) -> None:  # noqa: A002
            return

    server = HTTPServer(("127.0.0.1", 0), Handler)
    port = server.server_address[1]
    thread = threading.Thread(target=server.serve_forever, daemon=True)
    thread.start()
    try:
        adapter = HTTPTargetAdapter(
            url=f"http://127.0.0.1:{port}/ask",
            field_mapping={
                "answer": "data.reply",
                "sources": "data.docs",
                "context": "data.chunks",
                "trace_id": "data.trace",
            },
        )
        cases = [
            EvalCase(id="ok-case", question="What is RAG?", expected_sources=["doc1"]),
            EvalCase(id="fail-case", question="Trigger 500", expected_sources=["doc1"]),
        ]
        run_res = EvalRunner(judge=MockJudge()).run(cases, adapter, ["faithfulness", "retrieval"])
        assert len(run_res.cases) == 2
        assert run_res.cases[0].overall_passed is True
        assert run_res.cases[0].output.trace_id == "tr-xyz"
        assert run_res.cases[1].overall_passed is False
        assert "target_error" in run_res.cases[1].failure_types
    finally:
        server.shutdown()
        server.server_close()


def test_llm_target_missing_key_isolates_error(monkeypatch: object) -> None:
    import os

    os.environ.pop("OPENAI_API_KEY", None)
    adapter = LLMTargetAdapter(provider="openai", model="gpt-4o-mini")
    out = adapter.generate(EvalCase(id="c1", question="Hi"))
    assert out.error is not None
    assert "OPENAI_API_KEY" in out.error
