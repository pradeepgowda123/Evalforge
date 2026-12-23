"""Answer correctness (vs reference) and answer relevancy (to question) metrics."""

from __future__ import annotations

from evalforge_engine.contracts import EvalCase, Evidence, MetricResult, TargetOutput
from evalforge_engine.metrics.base import BaseMetric, MetricContext
from evalforge_engine.metrics.registry import register_metric

_CORRECTNESS_SYSTEM_PROMPT = (
    "You are an answer correctness evaluator. Compare the candidate answer against the "
    "reference answer. Respond strictly with JSON: "
    '{"score": float (0..1), "matched_points": [{"point": str, "detail": str}], '
    '"wrong_points": [{"point": str, "detail": str}], '
    '"missing_points": [{"point": str, "detail": str}]}.'
)

_RELEVANCY_SYSTEM_PROMPT = (
    "You are an answer relevancy evaluator. Judge whether the answer directly addresses "
    "the user question without off-topic filler. Respond strictly with JSON: "
    '{"score": float (0..1), "items": [{"claim": str, "verdict": "relevant"|"irrelevant", "detail": str}]}.'
)


@register_metric
class AnswerCorrectnessMetric(BaseMetric):
    """Structured rubric comparison of answer against ground-truth reference."""

    name = "answer_correctness"
    version = "1.0.0"
    description = "Compares answer against reference for matched, wrong, and missing points."
    default_threshold = 0.7
    higher_is_better = True
    required_inputs = ("question", "answer", "reference")
    requires_judge = True

    def _compute(
        self,
        case: EvalCase,
        output: TargetOutput,
        ctx: MetricContext,
        threshold: float,
    ) -> MetricResult:
        assert ctx.judge is not None
        resp = ctx.judge.evaluate_structured(
            task="answer_correctness",
            payload={
                "question": case.question,
                "answer": output.answer,
                "reference": case.reference,
            },
            system_prompt=_CORRECTNESS_SYSTEM_PROMPT,
            user_prompt=(
                f"Question: {case.question}\n"
                f"Reference: {case.reference}\n"
                f"Candidate Answer: {output.answer}"
            ),
            required_keys=("score",),
        )
        score = round(max(0.0, min(1.0, float(resp.data["score"]))), 4)
        evidence: list[Evidence] = []
        matched = list(resp.data.get("matched_points") or [])
        wrong = list(resp.data.get("wrong_points") or [])
        missing = list(resp.data.get("missing_points") or [])

        for pt in matched:
            evidence.append(
                Evidence(
                    claim=str(pt.get("point", "")),
                    verdict="matched",
                    source=case.reference,
                    detail=str(pt.get("detail", "")),
                )
            )
        for pt in wrong:
            evidence.append(
                Evidence(
                    claim=str(pt.get("point", "")),
                    verdict="wrong",
                    source=case.reference,
                    detail=str(pt.get("detail", "")),
                )
            )
        for pt in missing:
            evidence.append(
                Evidence(
                    claim=str(pt.get("point", "")),
                    verdict="missing",
                    source=case.reference,
                    detail=str(pt.get("detail", "")),
                )
            )
        if not evidence:
            evidence.append(
                Evidence(
                    claim="overall_comparison",
                    verdict="matched" if score >= threshold else "wrong",
                    source=case.reference,
                    detail=f"Rubric score={score:.2f}",
                )
            )

        passed = self.check_passed(score, threshold)
        return MetricResult(
            metric=self.name,
            version=self.version,
            score=score,
            threshold=threshold,
            passed=passed,
            explanation=(
                f"Correctness={score:.2f} (matched={len(matched)}, wrong={len(wrong)}, "
                f"missing={len(missing)}, threshold>={threshold:.2f})."
            ),
            evidence=evidence,
            judge_model=resp.judge_model,
            judge_prompt_version=resp.prompt_version,
            metadata={
                "matched_count": len(matched),
                "wrong_count": len(wrong),
                "missing_count": len(missing),
            },
        )


@register_metric
class AnswerRelevancyMetric(BaseMetric):
    """Evaluates how directly and completely the answer addresses the question."""

    name = "answer_relevancy"
    version = "1.0.0"
    description = "Measures whether the answer directly addresses the user question."
    default_threshold = 0.7
    higher_is_better = True
    required_inputs = ("question", "answer")
    requires_judge = True

    def _compute(
        self,
        case: EvalCase,
        output: TargetOutput,
        ctx: MetricContext,
        threshold: float,
    ) -> MetricResult:
        assert ctx.judge is not None
        resp = ctx.judge.evaluate_structured(
            task="answer_relevancy",
            payload={"question": case.question, "answer": output.answer},
            system_prompt=_RELEVANCY_SYSTEM_PROMPT,
            user_prompt=f"Question: {case.question}\nAnswer: {output.answer}",
            required_keys=("score",),
        )
        score = round(max(0.0, min(1.0, float(resp.data["score"]))), 4)
        items = list(resp.data.get("items") or [])
        evidence = [
            Evidence(
                claim=str(it.get("claim", "")),
                verdict=str(it.get("verdict", "relevant")),
                source=None,
                detail=str(it.get("detail", "")),
            )
            for it in items
        ]
        if not evidence:
            evidence.append(
                Evidence(
                    claim=output.answer[:120],
                    verdict="relevant" if score >= threshold else "irrelevant",
                    source=None,
                    detail=f"Relevancy score={score:.2f}",
                )
            )

        passed = self.check_passed(score, threshold)
        return MetricResult(
            metric=self.name,
            version=self.version,
            score=score,
            threshold=threshold,
            passed=passed,
            explanation=f"Answer relevancy={score:.2f} (threshold>={threshold:.2f}).",
            evidence=evidence,
            judge_model=resp.judge_model,
            judge_prompt_version=resp.prompt_version,
        )
