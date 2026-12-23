"""Faithfulness (claim-level) and Hallucination Rate metrics."""

from __future__ import annotations

import json
from typing import Any

from evalforge_engine.contracts import EvalCase, Evidence, MetricResult, TargetOutput
from evalforge_engine.judge import JudgeResponse
from evalforge_engine.metrics.base import BaseMetric, MetricContext, resolve_contexts
from evalforge_engine.metrics.registry import register_metric

_FAITHFULNESS_SYSTEM_PROMPT = (
    "You are an objective RAG faithfulness evaluator. Split the answer into atomic claims "
    "and classify each claim against the provided context as 'supported', 'unsupported', or "
    "'contradicted'. Respond strictly with JSON: "
    '{"claims": [{"claim": str, "verdict": "supported"|"unsupported"|"contradicted", '
    '"source": str|null, "detail": str}]}.'
)


def _get_claim_verdicts(
    case: EvalCase,
    output: TargetOutput,
    ctx: MetricContext,
) -> tuple[list[dict[str, Any]], JudgeResponse]:
    cache_key = f"faithfulness_claims:{case.id}"
    if cache_key in ctx.cache:
        return ctx.cache[cache_key]

    assert ctx.judge is not None
    contexts = resolve_contexts(case, output)
    payload = {
        "question": case.question,
        "answer": output.answer,
        "contexts": contexts,
    }
    user_prompt = (
        f"Question: {case.question}\n"
        f"Contexts:\n{json.dumps(contexts, indent=2)}\n"
        f"Answer: {output.answer}\n"
        "Extract atomic claims from the Answer and classify each."
    )
    resp = ctx.judge.evaluate_structured(
        task="faithfulness_claims",
        payload=payload,
        system_prompt=_FAITHFULNESS_SYSTEM_PROMPT,
        user_prompt=user_prompt,
        required_keys=("claims",),
    )
    claims = list(resp.data.get("claims") or [])
    ctx.cache[cache_key] = (claims, resp)
    return claims, resp


@register_metric
class FaithfulnessMetric(BaseMetric):
    """Claim-level faithfulness against retrieved context."""

    name = "faithfulness"
    version = "1.0.0"
    description = (
        "Splits answer into atomic claims and verifies each against retrieved context "
        "(supported=+1, unsupported=0, contradicted=-0.5)."
    )
    default_threshold = 0.75
    higher_is_better = True
    required_inputs = ("answer", "context")
    requires_judge = True

    def _compute(
        self,
        case: EvalCase,
        output: TargetOutput,
        ctx: MetricContext,
        threshold: float,
    ) -> MetricResult:
        claims, resp = _get_claim_verdicts(case, output, ctx)
        if not claims:
            return MetricResult(
                metric=self.name,
                version=self.version,
                score=0.0,
                threshold=threshold,
                passed=False,
                explanation="No verifiable claims could be extracted from the answer.",
                evidence=[
                    Evidence(
                        claim="<none>",
                        verdict="unsupported",
                        source=None,
                        detail="Empty or non-assertive answer",
                    )
                ],
                judge_model=resp.judge_model,
                judge_prompt_version=resp.prompt_version,
            )

        supported = 0
        unsupported = 0
        contradicted = 0
        evidence: list[Evidence] = []

        for item in claims:
            verdict = str(item.get("verdict", "unsupported")).lower()
            if verdict == "supported":
                supported += 1
            elif verdict == "contradicted":
                contradicted += 1
            else:
                verdict = "unsupported"
                unsupported += 1
            evidence.append(
                Evidence(
                    claim=str(item.get("claim", "")),
                    verdict=verdict,
                    source=str(item["source"]) if item.get("source") is not None else None,
                    detail=str(item.get("detail", "")),
                )
            )

        total = len(claims)
        raw_score = (supported - 0.5 * contradicted) / total
        score = round(max(0.0, min(1.0, raw_score)), 4)
        passed = self.check_passed(score, threshold)
        return MetricResult(
            metric=self.name,
            version=self.version,
            score=score,
            threshold=threshold,
            passed=passed,
            explanation=(
                f"{supported}/{total} claims supported, {unsupported} unsupported, "
                f"{contradicted} contradicted (score={score:.2f}, threshold>={threshold:.2f})."
            ),
            evidence=evidence,
            judge_model=resp.judge_model,
            judge_prompt_version=resp.prompt_version,
            metadata={
                "total_claims": total,
                "supported_claims": supported,
                "unsupported_claims": unsupported,
                "contradicted_claims": contradicted,
            },
        )


@register_metric
class HallucinationRateMetric(BaseMetric):
    """Proportion of unsupported or contradicted claims in the answer."""

    name = "hallucination_rate"
    version = "1.0.0"
    description = (
        "Fraction of answer claims that are unsupported or contradicted by retrieved context "
        "(lower is better)."
    )
    default_threshold = 0.25
    higher_is_better = False
    required_inputs = ("answer", "context")
    requires_judge = True

    def _compute(
        self,
        case: EvalCase,
        output: TargetOutput,
        ctx: MetricContext,
        threshold: float,
    ) -> MetricResult:
        claims, resp = _get_claim_verdicts(case, output, ctx)
        if not claims:
            return MetricResult(
                metric=self.name,
                version=self.version,
                score=0.0,
                threshold=threshold,
                passed=True,
                explanation="No claims extracted; hallucination rate is 0.00.",
                evidence=[
                    Evidence(
                        claim="<none>",
                        verdict="info",
                        source=None,
                        detail="No claims to evaluate",
                    )
                ],
                judge_model=resp.judge_model,
                judge_prompt_version=resp.prompt_version,
            )

        hallucinated = 0
        evidence: list[Evidence] = []
        for item in claims:
            verdict = str(item.get("verdict", "unsupported")).lower()
            if verdict != "supported":
                hallucinated += 1
            evidence.append(
                Evidence(
                    claim=str(item.get("claim", "")),
                    verdict=verdict,
                    source=str(item["source"]) if item.get("source") is not None else None,
                    detail=str(item.get("detail", "")),
                )
            )

        total = len(claims)
        score = round(hallucinated / total, 4)
        passed = self.check_passed(score, threshold)
        return MetricResult(
            metric=self.name,
            version=self.version,
            score=score,
            threshold=threshold,
            passed=passed,
            explanation=(
                f"{hallucinated}/{total} claims hallucinated "
                f"(rate={score:.2f}, threshold<={threshold:.2f})."
            ),
            evidence=evidence,
            judge_model=resp.judge_model,
            judge_prompt_version=resp.prompt_version,
            metadata={"total_claims": total, "hallucinated_claims": hallucinated},
        )
