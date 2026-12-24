"""Hardening tests: lower-is-better directionality, judge timeouts, HTTP isolation, CLI exit 2."""

from __future__ import annotations

import json
import threading
from http.server import BaseHTTPRequestHandler, HTTPServer
from pathlib import Path

from evalforge_engine.cli import main as cli_main
from evalforge_engine.compare import compare_runs
from evalforge_engine.contracts import EvalCase, TargetOutput
from evalforge_engine.judge import Judge, MockJudge
from evalforge_engine.metrics import MetricContext, registry
from evalforge_engine.reports import export_json
from evalforge_engine.runner import EvalRunner
from evalforge_engine.targets import HTTPTargetAdapter, ImportedTargetAdapter


class TimeoutJudge(Judge):
    """Judge that always times out to test retry exhaustion and error isolation."""

    def __init__(self) -> None:
        super().__init__(model="timeout-judge", prompt_version="v1", max_retries=2, backoff_base_s=0.0)
        self.calls = 0

    @property
    def provider_name(self) -> str:
        return "timeout-mock"

    def _call_model(self, system_prompt: str, user_prompt: str) -> str:
        self.calls += 1
        raise TimeoutError("simulated socket timeout")


def test_lower_is_better_directionality_in_thresholds_aggregates_and_compare() -> None:
    cases = [
        EvalCase(
            id="d1",
            question="What is RAG?",
            context=["RAG combines information retrieval with text generation."],
        )
    ]
    base_out = {
        "d1": TargetOutput(
            case_id="d1",
            answer="RAG combines information retrieval with text generation.",
            retrieved_context=cases[0].context,
            latency_ms=100.0,
            cost_usd=0.001,
        )
    }
    worse_out = {
        "d1": TargetOutput(
            case_id="d1",
            answer="RAG combines retrieval and generation. It always guarantees correct answers.",
            retrieved_context=cases[0].context,
            latency_ms=6000.0,
            cost_usd=0.08,
        )
    }
    better_out = {
        "d1": TargetOutput(
            case_id="d1",
            answer="RAG combines information retrieval with text generation.",
            retrieved_context=cases[0].context,
            latency_ms=50.0,
            cost_usd=0.0005,
        )
    }

    thresholds = {"hallucination_rate": 0.25, "latency": 5000.0, "cost": 0.05}
    runner = EvalRunner(judge=MockJudge(), thresholds=thresholds)
    metrics = ["hallucination_rate", "latency", "cost"]

    base_run = runner.run(cases, ImportedTargetAdapter(base_out), metrics)
    worse_run = runner.run(cases, ImportedTargetAdapter(worse_out), metrics)
    better_run = runner.run(cases, ImportedTargetAdapter(better_out), metrics)

    # Verify passed/threshold & aggregates
    assert base_run.pass_rate == 1.0
    assert base_run.aggregates["hallucination_rate"].mean == 0.0
    assert base_run.aggregates["latency"].mean == 100.0
    assert base_run.aggregates["cost"].mean == 0.001

    assert worse_run.pass_rate == 0.0
    assert worse_run.cases[0].metrics["hallucination_rate"].passed is False
    assert worse_run.cases[0].metrics["latency"].passed is False
    assert worse_run.cases[0].metrics["cost"].passed is False

    # Increasing lower-is-better metrics -> regression
    comp_worse = compare_runs(base_run, worse_run, tolerance=0.0001)
    assert comp_worse.passed is False
    assert set(comp_worse.dropped_metrics) == {"hallucination_rate", "latency", "cost"}
    assert comp_worse.metric_deltas["latency"].delta == 5900.0
    assert comp_worse.metric_deltas["cost"].delta == 0.079

    # Decreasing lower-is-better metrics -> improvement, NOT a regression
    comp_better = compare_runs(base_run, better_run, tolerance=0.0001)
    assert comp_better.passed is True
    assert comp_better.dropped_metrics == []
    assert comp_better.metric_deltas["latency"].delta == -50.0


def test_judge_timeout_retry_exhaustion_isolates_error() -> None:
    cases = [EvalCase(id="t1", question="Q", context=["Some context"])]
    out = {"t1": TargetOutput(case_id="t1", answer="Some answer.")}
    tj = TimeoutJudge()
    run_res = EvalRunner(judge=tj).run(cases, ImportedTargetAdapter(out), ["faithfulness"])

    assert tj.calls == 3  # 1 initial + 2 retries
    mr = run_res.cases[0].metrics["faithfulness"]
    assert mr.score is None
    assert mr.passed is False
    assert mr.error is not None and "simulated socket timeout" in mr.error
    assert run_res.aggregates["faithfulness"].errored_count == 1
    assert "judge_error" in run_res.cases[0].failure_types


def test_adversarial_high_overlap_irrelevant_context_precision() -> None:
    case = EvalCase(
        id="cp-adv",
        question="How does the Python asyncio event loop schedule coroutines?",
        context=["The Node.js JavaScript event loop schedules callbacks using libuv phases."],
    )
    out = TargetOutput(case_id="cp-adv", answer="irrelevant", retrieved_context=case.context)
    res = registry.get("context_precision").evaluate(case, out, MetricContext(judge=MockJudge()))
    assert res.score == 0.0
    assert res.passed is False


def test_http_target_timeout_isolation() -> None:
    class SlowHandler(BaseHTTPRequestHandler):
        def do_POST(self) -> None:  # noqa: N802
            import time

            time.sleep(0.3)
            self.send_response(200)
            self.end_headers()

        def log_message(self, format: str, *args: object) -> None:  # noqa: A002
            return

    server = HTTPServer(("127.0.0.1", 0), SlowHandler)
    port = server.server_address[1]
    thread = threading.Thread(target=server.serve_forever, daemon=True)
    thread.start()
    try:
        adapter = HTTPTargetAdapter(url=f"http://127.0.0.1:{port}/slow", timeout_s=0.05)
        out = adapter.generate(EvalCase(id="slow-1", question="Hi"))
        assert out.error is not None
    finally:
        server.shutdown()
        server.server_close()


def test_cli_exit_code_2_on_strict_mismatch_and_unmatched_outputs(tmp_path: Path) -> None:
    ds1 = tmp_path / "ds1.jsonl"
    ds2 = tmp_path / "ds2.jsonl"
    out1 = tmp_path / "out1.jsonl"
    ds1.write_text('{"id": "a", "question": "Q1", "context": ["C1"]}\n', encoding="utf-8")
    ds2.write_text('{"id": "b", "question": "Q2", "context": ["C2"]}\n', encoding="utf-8")
    out1.write_text(
        '{"case_id": "a", "answer": "C1"}\n{"case_id": "extra-99", "answer": "Unused"}\n',
        encoding="utf-8",
    )

    rep1 = tmp_path / "rep1.json"
    rc1 = cli_main(
        ["run", "--dataset", str(ds1), "--outputs", str(out1), "--metrics", "faithfulness", "--out", str(rep1)]
    )
    assert rc1 == 0
    rep1_data = json.loads(rep1.read_text(encoding="utf-8"))
    assert any("extra-99" in w for w in rep1_data["warnings"])

    runner = EvalRunner(judge=MockJudge())
    r2 = runner.run([EvalCase(id="b", question="Q2", context=["C2"])], ImportedTargetAdapter({"b": TargetOutput(case_id="b", answer="C2")}), ["faithfulness"])
    rep2 = export_json(r2, tmp_path / "rep2.json")

    assert cli_main(["compare", str(rep1), str(rep2), "--strict"]) == 2


def test_sentence_start_common_words_not_entities_but_real_names_detected() -> None:
    judge = MockJudge()
    metric = registry.get("faithfulness")

    from evalforge_engine.judge import _extract_entities

    # Sentence-start common words must not be extracted as named entities
    assert _extract_entities(
        "You can check status. The policy is clear. This applies globally. "
        "Customers get support. Refunds arrive within 5 days."
    ) == set()

    # Sentence-start common words ("You", "Customers", "Refunds", "This", "The") should not cause false entity swaps
    c1 = EvalCase(
        id="ent-1",
        question="Who can request a refund?",
        context=["Customers can request refunds within 14 days. The refund policy applies to annual plans."],
    )
    o1 = TargetOutput(
        case_id="ent-1",
        answer="You can request refunds within 14 days. This refund policy applies to annual plans.",
        retrieved_context=c1.context,
    )
    r1 = metric.evaluate(c1, o1, MetricContext(judge=judge))
    assert r1.score == 1.0
    assert r1.passed is True
    assert all(ev.verdict == "supported" for ev in r1.evidence)

    # Real name swap ("Priya Nair" -> "Rahul Mehta") must still be caught as contradicted
    c2 = EvalCase(
        id="ent-2",
        question="Who leads the billing team?",
        context=["Priya Nair leads the billing engineering team in Bengaluru."],
    )
    o2 = TargetOutput(
        case_id="ent-2",
        answer="Rahul Mehta leads the billing engineering team in Bengaluru.",
        retrieved_context=c2.context,
    )
    r2 = metric.evaluate(c2, o2, MetricContext(judge=judge))
    assert r2.score == 0.0
    assert r2.passed is False
    assert r2.evidence[0].verdict == "contradicted"


def test_compound_claim_splitting_catches_unsupported_middle_claim_and_new_action() -> None:
    judge = MockJudge()
    metric = registry.get("faithfulness")

    # Pattern: "A improves X, adds Y, and fixes Z" where middle claim ("adds fuzzy matching") is absent
    c1 = EvalCase(
        id="cmp-1",
        question="What did the indexer release change?",
        context=["The indexer speeds up search and fixes memory leaks."],
    )
    o1 = TargetOutput(
        case_id="cmp-1",
        answer="The indexer speeds up search, adds fuzzy matching, and fixes memory leaks.",
        retrieved_context=c1.context,
    )
    r1 = metric.evaluate(c1, o1, MetricContext(judge=judge))
    assert len(r1.evidence) == 3
    assert [ev.verdict for ev in r1.evidence] == ["supported", "unsupported", "supported"]
    assert r1.score == round(2 / 3, 4)
    assert r1.passed is False

    # Pattern: new feature/action absent from context must not pass via partial token overlap
    c2 = EvalCase(
        id="cmp-2",
        question="What does the backup service do?",
        context=["The backup service compresses snapshots nightly."],
    )
    o2 = TargetOutput(
        case_id="cmp-2",
        answer="The backup service compresses snapshots nightly and replicates across regions.",
        retrieved_context=c2.context,
    )
    r2 = metric.evaluate(c2, o2, MetricContext(judge=judge))
    assert len(r2.evidence) == 2
    assert r2.evidence[0].verdict == "supported"
    assert r2.evidence[1].verdict == "unsupported"
    assert r2.score == 0.5
    assert r2.passed is False
