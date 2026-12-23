"""Deterministic retrieval metrics: recall@k, precision@k, hit@k, and MRR."""

from __future__ import annotations

from evalforge_engine.contracts import EvalCase, Evidence, MetricResult, TargetOutput
from evalforge_engine.metrics.base import BaseMetric, MetricContext
from evalforge_engine.metrics.registry import register_metric


def compute_retrieval_stats(
    expected_sources: list[str],
    retrieved_sources: list[str],
    k: int | None = None,
) -> dict[str, float | int]:
    """Compute recall@k, precision@k, hit@k, and MRR deterministically."""
    if not expected_sources:
        return {"recall_at_k": 1.0, "precision_at_k": 1.0, "hit_at_k": 1.0, "mrr": 1.0, "k": 0}

    top = retrieved_sources[:k] if k is not None and k > 0 else retrieved_sources
    effective_k = len(top)
    expected_set = set(expected_sources)
    hits = [src for src in top if src in expected_set]
    unique_hits = set(hits)

    recall_at_k = len(unique_hits) / len(expected_set)
    precision_at_k = len(unique_hits) / effective_k if effective_k > 0 else 0.0
    hit_at_k = 1.0 if unique_hits else 0.0

    mrr = 0.0
    for rank, src in enumerate(top, start=1):
        if src in expected_set:
            mrr = 1.0 / rank
            break

    return {
        "recall_at_k": round(recall_at_k, 4),
        "precision_at_k": round(precision_at_k, 4),
        "hit_at_k": round(hit_at_k, 4),
        "mrr": round(mrr, 4),
        "k": effective_k,
    }


@register_metric
class RetrievalMetric(BaseMetric):
    """Deterministic source retrieval quality: recall@k, precision@k, hit@k, MRR."""

    name = "retrieval"
    version = "1.0.0"
    description = "Deterministic retrieval evaluation (recall@k, precision@k, hit@k, MRR)."
    default_threshold = 0.8
    higher_is_better = True
    required_inputs = ("expected_sources",)
    requires_judge = False

    def _compute(
        self,
        case: EvalCase,
        output: TargetOutput,
        ctx: MetricContext,
        threshold: float,
    ) -> MetricResult:
        stats = compute_retrieval_stats(
            expected_sources=case.expected_sources,
            retrieved_sources=output.retrieved_sources,
            k=ctx.top_k,
        )
        score = float(stats["recall_at_k"])
        passed = self.check_passed(score, threshold)

        retrieved_set = set(output.retrieved_sources[: ctx.top_k] if ctx.top_k else output.retrieved_sources)
        evidence: list[Evidence] = [
            Evidence(
                claim="recall@k",
                verdict="pass" if stats["recall_at_k"] >= threshold else "fail",
                source=None,
                detail=f"recall@k={stats['recall_at_k']:.4f} (k={stats['k']})",
            ),
            Evidence(
                claim="precision@k",
                verdict="info",
                source=None,
                detail=f"precision@k={stats['precision_at_k']:.4f} (k={stats['k']})",
            ),
            Evidence(
                claim="hit@k",
                verdict="pass" if stats["hit_at_k"] > 0 else "miss",
                source=None,
                detail=f"hit@k={stats['hit_at_k']:.4f} (k={stats['k']})",
            ),
            Evidence(
                claim="mrr",
                verdict="info",
                source=None,
                detail=f"mrr={stats['mrr']:.4f}",
            ),
        ]
        for src in case.expected_sources:
            if src in retrieved_set:
                rank = output.retrieved_sources.index(src) + 1
                evidence.append(
                    Evidence(
                        claim=f"expected_source:{src}",
                        verdict="hit",
                        source=src,
                        detail=f"Found at rank {rank}",
                    )
                )
            else:
                evidence.append(
                    Evidence(
                        claim=f"expected_source:{src}",
                        verdict="miss",
                        source=src,
                        detail="Expected source missing from retrieved_sources",
                    )
                )

        return MetricResult(
            metric=self.name,
            version=self.version,
            score=score,
            threshold=threshold,
            passed=passed,
            explanation=(
                f"recall@k={stats['recall_at_k']:.2f}, precision@k={stats['precision_at_k']:.2f}, "
                f"hit@k={stats['hit_at_k']:.2f}, MRR={stats['mrr']:.2f}."
            ),
            evidence=evidence,
            metadata=stats,
        )
