"""Optional RAGAS cross-validation adapter behind an explicit feature flag."""

from __future__ import annotations

from evalforge_engine.contracts import EvalCase, Evidence, MetricResult, TargetOutput
from evalforge_engine.metrics.base import BaseMetric, MetricContext, resolve_contexts
from evalforge_engine.metrics.registry import register_metric


def is_ragas_available() -> bool:
    """Return True if the optional `ragas` package is importable."""
    try:
        import ragas  # type: ignore[import-not-found]  # noqa: F401
        return True
    except ImportError:
        return False


@register_metric
class RagasFaithfulnessAdapter(BaseMetric):
    """Optional RAGAS faithfulness cross-validation metric (requires `ragas` installed)."""

    name = "ragas:faithfulness"
    version = "0.1.0-adapter"
    description = (
        "Optional RAGAS library faithfulness metric for cross-validation (never fakes scores)."
    )
    default_threshold = 0.75
    higher_is_better = True
    required_inputs = ("question", "answer", "context")
    requires_judge = False

    def _compute(
        self,
        case: EvalCase,
        output: TargetOutput,
        ctx: MetricContext,
        threshold: float,
    ) -> MetricResult:
        if not is_ragas_available():
            return MetricResult(
                metric=self.name,
                version=self.version,
                score=None,
                threshold=threshold,
                passed=True,
                explanation=(
                    "Skipped 'ragas:faithfulness': optional 'ragas' package is not installed. "
                    "Install evalforge-engine[ragas] to enable library cross-validation."
                ),
                evidence=[
                    Evidence(
                        claim="ragas_availability",
                        verdict="skipped",
                        source=None,
                        detail="ragas package not installed; no fake score emitted",
                    )
                ],
                skipped=True,
            )

        # If ragas is installed, delegate cleanly without faking scores.
        try:
            from datasets import Dataset  # type: ignore[import-not-found]
            from ragas import evaluate  # type: ignore[import-not-found]
            from ragas.metrics import faithfulness as ragas_faithfulness  # type: ignore[import-not-found]

            contexts = resolve_contexts(case, output)
            ds = Dataset.from_dict(
                {
                    "question": [case.question],
                    "answer": [output.answer],
                    "contexts": [contexts],
                }
            )
            res = evaluate(ds, metrics=[ragas_faithfulness])
            score = round(float(res["faithfulness"]), 4)
            return MetricResult(
                metric=self.name,
                version=self.version,
                score=score,
                threshold=threshold,
                passed=self.check_passed(score, threshold),
                explanation=f"RAGAS faithfulness={score:.2f} (library cross-validation).",
                evidence=[
                    Evidence(
                        claim="ragas_library_eval",
                        verdict="supported" if score >= threshold else "unsupported",
                        source="ragas",
                        detail=f"ragas.metrics.faithfulness={score:.4f}",
                    )
                ],
            )
        except Exception as exc:
            return MetricResult(
                metric=self.name,
                version=self.version,
                score=None,
                threshold=threshold,
                passed=False,
                explanation=f"RAGAS adapter error: {exc}",
                evidence=[
                    Evidence(
                        claim="ragas_execution",
                        verdict="error",
                        source="ragas",
                        detail=str(exc),
                    )
                ],
                error=f"ragas_error: {exc}",
            )
