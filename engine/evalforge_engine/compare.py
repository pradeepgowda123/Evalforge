"""Pure-logic run comparison and regression gating (no database)."""

from __future__ import annotations

from dataclasses import asdict, dataclass, field
from typing import Any

from evalforge_engine.contracts import RunResult
from evalforge_engine.metrics import registry


class ComparisonMismatchError(ValueError):
    """Raised in strict mode when compared runs differ in dataset or metric config."""


@dataclass(slots=True)
class MetricDelta:
    """Metric-by-metric comparison between baseline and candidate runs."""

    metric: str
    baseline_mean: float | None
    candidate_mean: float | None
    delta: float | None
    baseline_pass_rate: float | None
    candidate_pass_rate: float | None
    higher_is_better: bool
    regressed: bool
    detail: str = ""

    def to_dict(self) -> dict[str, Any]:
        return asdict(self)


@dataclass(slots=True)
class NewlyFailedCase:
    """Case that passed in baseline but failed in candidate."""

    case_id: str
    question: str
    newly_failed_metrics: list[str]
    failure_types: list[str]

    def to_dict(self) -> dict[str, Any]:
        return asdict(self)


@dataclass(slots=True)
class ComparisonResult:
    """Full comparison report and regression gate verdict."""

    baseline_run_id: str
    candidate_run_id: str
    tolerance: float
    passed: bool
    metric_deltas: dict[str, MetricDelta] = field(default_factory=dict)
    dropped_metrics: list[str] = field(default_factory=list)
    newly_failed_cases: list[NewlyFailedCase] = field(default_factory=list)
    warnings: list[str] = field(default_factory=list)

    def to_dict(self) -> dict[str, Any]:
        return {
            "baseline_run_id": self.baseline_run_id,
            "candidate_run_id": self.candidate_run_id,
            "tolerance": self.tolerance,
            "passed": self.passed,
            "metric_deltas": {k: v.to_dict() for k, v in self.metric_deltas.items()},
            "dropped_metrics": list(self.dropped_metrics),
            "newly_failed_cases": [c.to_dict() for c in self.newly_failed_cases],
            "warnings": list(self.warnings),
        }


def compare_runs(
    baseline: RunResult,
    candidate: RunResult,
    tolerance: float = 0.02,
    strict: bool = False,
) -> ComparisonResult:
    """Compare candidate against baseline, checking regressions and config compatibility."""
    warnings: list[str] = []

    if baseline.config.dataset_version != candidate.config.dataset_version:
        warnings.append(
            f"Dataset version mismatch: baseline={baseline.config.dataset_version} "
            f"vs candidate={candidate.config.dataset_version}"
        )
    if baseline.config.metric_versions != candidate.config.metric_versions:
        warnings.append(
            f"Metric version mismatch: baseline={baseline.config.metric_versions} "
            f"vs candidate={candidate.config.metric_versions}"
        )
    if baseline.config.metric_thresholds != candidate.config.metric_thresholds:
        warnings.append(
            f"Metric threshold mismatch: baseline={baseline.config.metric_thresholds} "
            f"vs candidate={candidate.config.metric_thresholds}"
        )

    if strict and warnings:
        raise ComparisonMismatchError("; ".join(warnings))

    all_metrics = sorted(set(baseline.aggregates.keys()) | set(candidate.aggregates.keys()))
    metric_deltas: dict[str, MetricDelta] = {}
    dropped_metrics: list[str] = []

    for m_name in all_metrics:
        b_agg = baseline.aggregates.get(m_name)
        c_agg = candidate.aggregates.get(m_name)
        b_mean = b_agg.mean if b_agg else None
        c_mean = c_agg.mean if c_agg else None
        b_pr = b_agg.pass_rate if b_agg else None
        c_pr = c_agg.pass_rate if c_agg else None

        try:
            higher_is_better = registry.get(m_name).higher_is_better
        except KeyError:
            higher_is_better = True

        delta: float | None = None
        regressed = False
        detail = ""

        if b_mean is not None and c_mean is not None:
            delta = round(c_mean - b_mean, 4)
            if higher_is_better:
                regressed = c_mean < (b_mean - tolerance)
            else:
                regressed = c_mean > (b_mean + tolerance)
            if regressed:
                dropped_metrics.append(m_name)
                detail = f"Regressed beyond tolerance ({tolerance:.3f}): delta={delta:+.4f}"
            else:
                detail = f"Within tolerance: delta={delta:+.4f}"
        elif b_mean is not None and c_mean is None:
            regressed = True
            dropped_metrics.append(m_name)
            detail = "Metric missing or unevaluated in candidate run"
        else:
            detail = "Metric only present in candidate run"

        metric_deltas[m_name] = MetricDelta(
            metric=m_name,
            baseline_mean=b_mean,
            candidate_mean=c_mean,
            delta=delta,
            baseline_pass_rate=b_pr,
            candidate_pass_rate=c_pr,
            higher_is_better=higher_is_better,
            regressed=regressed,
            detail=detail,
        )

    base_cases = {c.case_id: c for c in baseline.cases}
    newly_failed: list[NewlyFailedCase] = []
    for c_case in candidate.cases:
        b_case = base_cases.get(c_case.case_id)
        if b_case is None:
            continue
        if b_case.overall_passed and not c_case.overall_passed:
            failed_m = [
                name
                for name, mr in c_case.metrics.items()
                if not mr.skipped and not mr.passed
            ]
            newly_failed.append(
                NewlyFailedCase(
                    case_id=c_case.case_id,
                    question=c_case.case.question,
                    newly_failed_metrics=failed_m,
                    failure_types=list(c_case.failure_types),
                )
            )

    passed = (len(dropped_metrics) == 0) and (len(newly_failed) == 0)
    return ComparisonResult(
        baseline_run_id=baseline.run_id,
        candidate_run_id=candidate.run_id,
        tolerance=tolerance,
        passed=passed,
        metric_deltas=metric_deltas,
        dropped_metrics=dropped_metrics,
        newly_failed_cases=newly_failed,
        warnings=warnings,
    )
