"""Tests for all metrics, MockJudge, missing-input skips, and malformed judge handling."""

from __future__ import annotations

from evalforge_engine.contracts import EvalCase, TargetOutput
from evalforge_engine.judge import Judge, MockJudge
from evalforge_engine.metrics import MetricContext, is_ragas_available, registry


class MalformedJudge(Judge):
    """Judge that always returns invalid JSON to test retry + error isolation."""

    def __init__(self) -> None:
        super().__init__(model="broken-judge", prompt_version="v1", max_retries=1, backoff_base_s=0.0)
        self.calls = 0

    @property
    def provider_name(self) -> str:
        return "broken"

    def _call_model(self, system_prompt: str, user_prompt: str) -> str:
        self.calls += 1
        return "not valid json {"


def test_faithfulness_and_hallucination_unsupported_claim() -> None:
    case = EvalCase(
        id="rag-01",
        question="What is RAG?",
        context=["RAG combines information retrieval with text generation."],
    )
    out = TargetOutput(
        case_id="rag-01",
        answer="RAG combines retrieval and generation. It always guarantees correct answers.",
        retrieved_context=["RAG combines information retrieval with text generation."],
    )
    ctx = MetricContext(judge=MockJudge())
    faith = registry.get("faithfulness").evaluate(case, out, ctx)
    halluc = registry.get("hallucination_rate").evaluate(case, out, ctx)

    assert faith.score == 0.5
    assert faith.passed is False
    assert faith.judge_model == "mock-deterministic-v1"
    assert faith.judge_prompt_version == "v1"
    assert len(faith.evidence) == 2
    assert faith.evidence[0].verdict == "supported"
    assert faith.evidence[1].verdict == "unsupported"

    assert halluc.score == 0.5
    assert halluc.passed is False


def test_faithfulness_contradiction_penalized() -> None:
    case = EvalCase(
        id="c-contra",
        question="When was Transformer introduced?",
        context=["The Transformer architecture was introduced in 2017."],
    )
    out = TargetOutput(
        case_id="c-contra",
        answer="The Transformer architecture was introduced in 2020.",
    )
    ctx = MetricContext(judge=MockJudge())
    faith = registry.get("faithfulness").evaluate(case, out, ctx)
    assert faith.score == 0.0
    assert faith.passed is False
    assert faith.evidence[0].verdict == "contradicted"


def test_correctness_relevancy_context_retrieval_performance() -> None:
    case = EvalCase(
        id="c-all",
        question="What is hybrid search?",
        context=[
            "Hybrid search combines dense vector similarity with sparse BM25 keyword matching.",
            "Bananas are yellow tropical fruits.",
        ],
        reference="Hybrid search combines dense vector similarity with sparse BM25 keyword matching.",
        expected_sources=["doc-hybrid", "doc-bm25"],
    )
    out = TargetOutput(
        case_id="c-all",
        answer="Hybrid search combines dense vector similarity with sparse BM25 keyword matching.",
        retrieved_sources=["doc-other", "doc-hybrid"],
        retrieved_context=case.context,
        latency_ms=250.0,
        tokens=1000,
    )
    ctx = MetricContext(judge=MockJudge(), target_model="gpt-4o-mini")

    corr = registry.get("answer_correctness").evaluate(case, out, ctx)
    assert corr.score is not None and corr.score >= 0.9
    assert corr.evidence

    rel = registry.get("answer_relevancy").evaluate(case, out, ctx)
    assert rel.score is not None and rel.score >= 0.7
    assert rel.evidence

    cp = registry.get("context_precision").evaluate(case, out, ctx)
    assert cp.score == 0.5
    assert len(cp.evidence) == 2

    cr = registry.get("context_recall").evaluate(case, out, ctx)
    assert cr.score == 1.0
    assert cr.evidence

    ret = registry.get("retrieval").evaluate(case, out, ctx)
    assert ret.score == 0.5  # 1 of 2 expected_sources found
    assert ret.metadata["mrr"] == 0.5  # doc-hybrid at rank 2
    assert ret.metadata["hit_at_k"] == 1.0
    assert ret.metadata["precision_at_k"] == 0.5
    ev_claims = {ev.claim for ev in ret.evidence}
    assert {"recall@k", "precision@k", "hit@k", "mrr"}.issubset(ev_claims)
    assert len(ret.evidence) == 6  # 4 sub-scores + 2 expected_sources

    perf = registry.get("performance").evaluate(case, out, ctx)
    assert perf.score == 1.0
    assert perf.metadata["cost_usd"] is not None and perf.metadata["cost_usd"] > 0


def test_missing_inputs_skip_cleanly() -> None:
    case = EvalCase(id="c-skip", question="What is RAG?")
    out = TargetOutput(case_id="c-skip", answer="RAG is retrieval-augmented generation.")
    ctx = MetricContext(judge=MockJudge())

    corr = registry.get("answer_correctness").evaluate(case, out, ctx)
    assert corr.skipped is True
    assert corr.score is None
    assert corr.passed is True
    assert "reference" in corr.explanation

    ret = registry.get("retrieval").evaluate(case, out, ctx)
    assert ret.skipped is True


def test_malformed_judge_marks_metric_errored_without_crashing() -> None:
    case = EvalCase(id="c-err", question="Q", context=["Some context"])
    out = TargetOutput(case_id="c-err", answer="Some answer.")
    broken = MalformedJudge()
    ctx = MetricContext(judge=broken)

    res = registry.get("faithfulness").evaluate(case, out, ctx)
    assert broken.calls == 2  # initial + 1 retry
    assert res.score is None
    assert res.passed is False
    assert res.error is not None and res.error.startswith("judge_error:")


def test_ragas_adapter_feature_flag() -> None:
    case = EvalCase(id="c-ragas", question="Q", context=["ctx"])
    out = TargetOutput(case_id="c-ragas", answer="ans")
    res = registry.get("ragas:faithfulness").evaluate(case, out, MetricContext())
    if not is_ragas_available():
        assert res.skipped is True
        assert res.score is None
