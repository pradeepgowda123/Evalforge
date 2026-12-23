"""Deterministic performance metric: latency, tokens, and estimated cost."""

from __future__ import annotations

from evalforge_engine.contracts import EvalCase, Evidence, MetricResult, TargetOutput
from evalforge_engine.metrics.base import BaseMetric, MetricContext
from evalforge_engine.metrics.registry import register_metric


def estimate_cost_usd(
    tokens: int | None,
    model: str | None,
    pricing_table: dict[str, dict[str, float]],
) -> float | None:
    """Estimate cost in USD from total tokens assuming a 70/30 input/output split."""
    if tokens is None or not model or model not in pricing_table:
        return None
    rates = pricing_table[model]
    in_rate = float(rates.get("input_per_1m", 0.0))
    out_rate = float(rates.get("output_per_1m", 0.0))
    in_tokens = tokens * 0.7
    out_tokens = tokens * 0.3
    return round((in_tokens * in_rate + out_tokens * out_rate) / 1_000_000.0, 6)


@register_metric
class PerformanceMetric(BaseMetric):
    """Evaluates latency, token usage, and estimated cost against configurable budgets."""

    name = "performance"
    version = "1.0.0"
    description = "Evaluates latency_ms, tokens, and estimated cost_usd against budgets."
    default_threshold = 0.7
    higher_is_better = True
    required_inputs = ()
    requires_judge = False

    def _compute(
        self,
        case: EvalCase,
        output: TargetOutput,
        ctx: MetricContext,
        threshold: float,
    ) -> MetricResult:
        if output.latency_ms is None and output.tokens is None and output.cost_usd is None:
            return MetricResult(
                metric=self.name,
                version=self.version,
                score=None,
                threshold=threshold,
                passed=True,
                explanation="Skipped 'performance': no latency_ms, tokens, or cost_usd reported.",
                evidence=[
                    Evidence(
                        claim="telemetry_check",
                        verdict="skipped",
                        source=None,
                        detail="No latency, token, or cost telemetry on TargetOutput",
                    )
                ],
                skipped=True,
            )

        evidence: list[Evidence] = []
        subscores: list[float] = []

        if output.latency_ms is not None:
            lat_score = max(0.0, min(1.0, 1.0 - max(0.0, output.latency_ms - ctx.latency_budget_ms) / ctx.latency_budget_ms))
            if output.latency_ms <= ctx.latency_budget_ms:
                lat_score = 1.0
            subscores.append(lat_score)
            evidence.append(
                Evidence(
                    claim="latency_ms",
                    verdict="pass" if output.latency_ms <= ctx.latency_budget_ms else "over_budget",
                    source=None,
                    detail=f"{output.latency_ms:.1f}ms (budget <= {ctx.latency_budget_ms:.1f}ms)",
                )
            )

        cost = output.cost_usd
        if cost is None:
            cost = estimate_cost_usd(output.tokens, ctx.target_model, ctx.pricing_table)

        if cost is not None:
            cost_score = 1.0 if cost <= ctx.cost_budget_usd else max(
                0.0, 1.0 - (cost - ctx.cost_budget_usd) / max(1e-9, ctx.cost_budget_usd)
            )
            subscores.append(cost_score)
            evidence.append(
                Evidence(
                    claim="cost_usd",
                    verdict="pass" if cost <= ctx.cost_budget_usd else "over_budget",
                    source=None,
                    detail=f"${cost:.6f} (budget <= ${ctx.cost_budget_usd:.6f})",
                )
            )

        if output.tokens is not None:
            evidence.append(
                Evidence(
                    claim="tokens",
                    verdict="info",
                    source=None,
                    detail=f"{output.tokens} total tokens",
                )
            )
            if not subscores:
                subscores.append(1.0)

        score = round(sum(subscores) / len(subscores), 4)
        passed = self.check_passed(score, threshold)
        return MetricResult(
            metric=self.name,
            version=self.version,
            score=score,
            threshold=threshold,
            passed=passed,
            explanation=(
                f"Performance score={score:.2f} "
                f"(latency_ms={output.latency_ms}, tokens={output.tokens}, cost_usd={cost})."
            ),
            evidence=evidence,
            metadata={"latency_ms": output.latency_ms, "tokens": output.tokens, "cost_usd": cost},
        )


@register_metric
class LatencyMetric(BaseMetric):
    """Lower-is-better latency metric in milliseconds."""

    name = "latency"
    version = "1.0.0"
    description = "Target latency in milliseconds (lower is better)."
    default_threshold = 5000.0
    higher_is_better = False
    required_inputs = ()
    requires_judge = False

    def _compute(
        self,
        case: EvalCase,
        output: TargetOutput,
        ctx: MetricContext,
        threshold: float,
    ) -> MetricResult:
        if output.latency_ms is None:
            return MetricResult(
                metric=self.name,
                version=self.version,
                score=None,
                threshold=threshold,
                passed=True,
                explanation="Skipped 'latency': no latency_ms reported.",
                evidence=[
                    Evidence(
                        claim="latency_ms",
                        verdict="skipped",
                        source=None,
                        detail="No latency_ms on TargetOutput",
                    )
                ],
                skipped=True,
            )
        score = round(float(output.latency_ms), 2)
        passed = self.check_passed(score, threshold)
        return MetricResult(
            metric=self.name,
            version=self.version,
            score=score,
            threshold=threshold,
            passed=passed,
            explanation=f"Latency={score:.2f}ms (threshold<={threshold:.2f}ms).",
            evidence=[
                Evidence(
                    claim="latency_ms",
                    verdict="pass" if passed else "over_budget",
                    source=None,
                    detail=f"{score:.2f}ms (threshold<={threshold:.2f}ms)",
                )
            ],
            metadata={"latency_ms": score},
        )


@register_metric
class CostMetric(BaseMetric):
    """Lower-is-better estimated cost metric in USD."""

    name = "cost"
    version = "1.0.0"
    description = "Estimated target cost in USD (lower is better)."
    default_threshold = 0.05
    higher_is_better = False
    required_inputs = ()
    requires_judge = False

    def _compute(
        self,
        case: EvalCase,
        output: TargetOutput,
        ctx: MetricContext,
        threshold: float,
    ) -> MetricResult:
        cost = output.cost_usd
        if cost is None:
            cost = estimate_cost_usd(output.tokens, ctx.target_model, ctx.pricing_table)
        if cost is None:
            return MetricResult(
                metric=self.name,
                version=self.version,
                score=None,
                threshold=threshold,
                passed=True,
                explanation="Skipped 'cost': no cost_usd or pricing-table token estimate.",
                evidence=[
                    Evidence(
                        claim="cost_usd",
                        verdict="skipped",
                        source=None,
                        detail="No cost_usd or priced model tokens on TargetOutput",
                    )
                ],
                skipped=True,
            )
        score = round(float(cost), 6)
        passed = self.check_passed(score, threshold)
        return MetricResult(
            metric=self.name,
            version=self.version,
            score=score,
            threshold=threshold,
            passed=passed,
            explanation=f"Cost=${score:.6f} (threshold<=${threshold:.6f}).",
            evidence=[
                Evidence(
                    claim="cost_usd",
                    verdict="pass" if passed else "over_budget",
                    source=None,
                    detail=f"${score:.6f} (threshold<=${threshold:.6f})",
                )
            ],
            metadata={"cost_usd": score, "tokens": output.tokens},
        )
