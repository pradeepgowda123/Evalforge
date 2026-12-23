"""Context precision and context recall metrics."""

from __future__ import annotations

import json

from evalforge_engine.contracts import EvalCase, Evidence, MetricResult, TargetOutput
from evalforge_engine.metrics.base import BaseMetric, MetricContext, resolve_contexts
from evalforge_engine.metrics.registry import register_metric

_CONTEXT_PRECISION_PROMPT = (
    "You are a RAG context precision evaluator. For each retrieved context chunk, determine "
    "if it is relevant to answering the question. Respond strictly with JSON: "
    '{"score": float (0..1), "items": [{"claim": str, "verdict": "relevant"|"irrelevant", '
    '"source": str|null, "detail": str}]}.'
)

_CONTEXT_RECALL_PROMPT = (
    "You are a RAG context recall evaluator. Check whether the retrieved context contains "
    "all facts needed by the reference answer. Respond strictly with JSON: "
    '{"score": float (0..1), "items": [{"claim": str, "verdict": "supported"|"missing", '
    '"source": str|null, "detail": str}]}.'
)


@register_metric
class ContextPrecisionMetric(BaseMetric):
    """Measures fraction of retrieved context chunks that are relevant to the question."""

    name = "context_precision"
    version = "1.0.0"
    description = "Fraction of retrieved context chunks relevant to the question."
    default_threshold = 0.7
    higher_is_better = True
    required_inputs = ("question", "context")
    requires_judge = True

    def _compute(
        self,
        case: EvalCase,
        output: TargetOutput,
        ctx: MetricContext,
        threshold: float,
    ) -> MetricResult:
        assert ctx.judge is not None
        contexts = resolve_contexts(case, output)
        resp = ctx.judge.evaluate_structured(
            task="context_precision",
            payload={
                "question": case.question,
                "reference": case.reference,
                "contexts": contexts,
            },
            system_prompt=_CONTEXT_PRECISION_PROMPT,
            user_prompt=(
                f"Question: {case.question}\n"
                f"Retrieved Contexts:\n{json.dumps(contexts, indent=2)}"
            ),
            required_keys=("score",),
        )
        score = round(max(0.0, min(1.0, float(resp.data["score"]))), 4)
        items = list(resp.data.get("items") or [])
        evidence = [
            Evidence(
                claim=str(it.get("claim", "")),
                verdict=str(it.get("verdict", "relevant")),
                source=str(it["source"]) if it.get("source") is not None else None,
                detail=str(it.get("detail", "")),
            )
            for it in items
        ]
        if not evidence:
            evidence.append(
                Evidence(
                    claim="context_chunks",
                    verdict="relevant" if score >= threshold else "irrelevant",
                    source=None,
                    detail=f"Context precision={score:.2f}",
                )
            )
        passed = self.check_passed(score, threshold)
        return MetricResult(
            metric=self.name,
            version=self.version,
            score=score,
            threshold=threshold,
            passed=passed,
            explanation=f"Context precision={score:.2f} across {len(contexts)} chunk(s) (threshold>={threshold:.2f}).",
            evidence=evidence,
            judge_model=resp.judge_model,
            judge_prompt_version=resp.prompt_version,
        )


@register_metric
class ContextRecallMetric(BaseMetric):
    """Measures whether retrieved context contains the information required by reference."""

    name = "context_recall"
    version = "1.0.0"
    description = "Fraction of reference facts covered by retrieved context."
    default_threshold = 0.7
    higher_is_better = True
    required_inputs = ("context", "reference")
    requires_judge = True

    def _compute(
        self,
        case: EvalCase,
        output: TargetOutput,
        ctx: MetricContext,
        threshold: float,
    ) -> MetricResult:
        assert ctx.judge is not None
        contexts = resolve_contexts(case, output)
        resp = ctx.judge.evaluate_structured(
            task="context_recall",
            payload={"reference": case.reference, "contexts": contexts},
            system_prompt=_CONTEXT_RECALL_PROMPT,
            user_prompt=(
                f"Reference: {case.reference}\n"
                f"Retrieved Contexts:\n{json.dumps(contexts, indent=2)}"
            ),
            required_keys=("score",),
        )
        score = round(max(0.0, min(1.0, float(resp.data["score"]))), 4)
        items = list(resp.data.get("items") or [])
        evidence = [
            Evidence(
                claim=str(it.get("claim", "")),
                verdict=str(it.get("verdict", "supported")),
                source=str(it["source"]) if it.get("source") is not None else None,
                detail=str(it.get("detail", "")),
            )
            for it in items
        ]
        if not evidence:
            evidence.append(
                Evidence(
                    claim="reference_coverage",
                    verdict="supported" if score >= threshold else "missing",
                    source=case.reference,
                    detail=f"Context recall={score:.2f}",
                )
            )
        passed = self.check_passed(score, threshold)
        return MetricResult(
            metric=self.name,
            version=self.version,
            score=score,
            threshold=threshold,
            passed=passed,
            explanation=f"Context recall={score:.2f} (threshold>={threshold:.2f}).",
            evidence=evidence,
            judge_model=resp.judge_model,
            judge_prompt_version=resp.prompt_version,
        )
