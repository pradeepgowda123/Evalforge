"""Base metric interface and evaluation context."""

from __future__ import annotations

from abc import ABC, abstractmethod
from dataclasses import dataclass, field
from typing import Any

from evalforge_engine.contracts import EvalCase, Evidence, MetricResult, TargetOutput
from evalforge_engine.judge import Judge, JudgeExecutionError

DEFAULT_PRICING_TABLE: dict[str, dict[str, float]] = {
    "gpt-4o-mini": {"input_per_1m": 0.15, "output_per_1m": 0.60},
    "gpt-4o": {"input_per_1m": 2.50, "output_per_1m": 10.00},
    "gemini-2.0-flash": {"input_per_1m": 0.10, "output_per_1m": 0.40},
    "gemini-1.5-pro": {"input_per_1m": 1.25, "output_per_1m": 5.00},
    "llama3.1": {"input_per_1m": 0.0, "output_per_1m": 0.0},
}


@dataclass(slots=True)
class MetricContext:
    """Shared per-run/per-case context passed to metrics during evaluation."""

    judge: Judge | None = None
    thresholds: dict[str, float] = field(default_factory=dict)
    pricing_table: dict[str, dict[str, float]] = field(
        default_factory=lambda: dict(DEFAULT_PRICING_TABLE)
    )
    target_model: str | None = None
    top_k: int | None = None
    latency_budget_ms: float = 5000.0
    cost_budget_usd: float = 0.05
    cache: dict[str, Any] = field(default_factory=dict)


def resolve_contexts(case: EvalCase, output: TargetOutput) -> list[str]:
    """Use target's retrieved_context if present, falling back to case.context."""
    if output.retrieved_context:
        return output.retrieved_context
    return case.context


class BaseMetric(ABC):
    """Abstract base class for all EvalForge metrics."""

    name: str = ""
    version: str = "1.0.0"
    description: str = ""
    default_threshold: float = 0.7
    higher_is_better: bool = True
    required_inputs: tuple[str, ...] = ()
    requires_judge: bool = False

    def threshold_for(self, ctx: MetricContext) -> float:
        return ctx.thresholds.get(self.name, self.default_threshold)

    def check_passed(self, score: float, threshold: float) -> bool:
        if self.higher_is_better:
            return score >= threshold
        return score <= threshold

    def check_required_inputs(self, case: EvalCase, output: TargetOutput) -> list[str]:
        """Return list of missing required input field names."""
        missing: list[str] = []
        contexts = resolve_contexts(case, output)
        for req in self.required_inputs:
            if req == "question" and not case.question.strip():
                missing.append("question")
            elif req == "answer" and not output.answer.strip():
                missing.append("answer")
            elif req == "reference" and not (case.reference and case.reference.strip()):
                missing.append("reference")
            elif req == "context" and not contexts:
                missing.append("retrieved_context/context")
            elif req == "expected_sources" and not case.expected_sources:
                missing.append("expected_sources")
            elif req == "retrieved_sources" and not output.retrieved_sources:
                missing.append("retrieved_sources")
        return missing

    def evaluate(
        self, case: EvalCase, output: TargetOutput, ctx: MetricContext
    ) -> MetricResult:
        """Validate inputs, handle target/judge errors cleanly, and compute MetricResult."""
        threshold = self.threshold_for(ctx)

        if output.error:
            return MetricResult(
                metric=self.name,
                version=self.version,
                score=None,
                threshold=threshold,
                passed=False,
                explanation=f"Target failed for case '{case.id}': {output.error}",
                evidence=[
                    Evidence(
                        claim="target_execution",
                        verdict="error",
                        source=None,
                        detail=output.error,
                    )
                ],
                skipped=False,
                error=f"target_error: {output.error}",
            )

        missing = self.check_required_inputs(case, output)
        if missing:
            return MetricResult(
                metric=self.name,
                version=self.version,
                score=None,
                threshold=threshold,
                passed=True,
                explanation=f"Skipped '{self.name}': missing required inputs ({', '.join(missing)})",
                evidence=[
                    Evidence(
                        claim="required_inputs",
                        verdict="skipped",
                        source=None,
                        detail=f"Missing: {', '.join(missing)}",
                    )
                ],
                skipped=True,
            )

        if self.requires_judge and ctx.judge is None:
            return MetricResult(
                metric=self.name,
                version=self.version,
                score=None,
                threshold=threshold,
                passed=False,
                explanation=f"Metric '{self.name}' requires a Judge, but none was configured.",
                evidence=[
                    Evidence(
                        claim="judge_config",
                        verdict="error",
                        source=None,
                        detail="No Judge configured",
                    )
                ],
                error="judge_error: no judge configured",
            )

        try:
            result = self._compute(case, output, ctx, threshold)
        except JudgeExecutionError as exc:
            return MetricResult(
                metric=self.name,
                version=self.version,
                score=None,
                threshold=threshold,
                passed=False,
                explanation=f"Judge error during '{self.name}': {exc}",
                evidence=[
                    Evidence(
                        claim="judge_execution",
                        verdict="error",
                        source=None,
                        detail=str(exc),
                    )
                ],
                error=f"judge_error: {exc}",
                judge_model=ctx.judge.model if ctx.judge else None,
                judge_prompt_version=ctx.judge.prompt_version if ctx.judge else None,
            )

        if result.score is not None and not result.evidence:
            raise AssertionError(
                f"Metric '{self.name}' produced score {result.score} without evidence"
            )
        return result

    @abstractmethod
    def _compute(
        self,
        case: EvalCase,
        output: TargetOutput,
        ctx: MetricContext,
        threshold: float,
    ) -> MetricResult:
        """Compute the metric assuming required inputs and judge are available."""
