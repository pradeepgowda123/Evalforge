"""Budget guard enforcing case, judge time, and estimated cost caps before run execution."""

from __future__ import annotations

from dataclasses import dataclass

from evalforge_engine.metrics import registry

from backend.app.core.config import get_settings
from backend.app.core.errors import APIError

# Empirical per-(case x judge_metric) latency & cost estimates based on real TechVault benchmark
# (Ollama qwen2.5:7b CPU took ~127s/case across 3 judge metrics ≈ 42s per judge-metric call).
SECONDS_PER_JUDGE_METRIC: dict[str, float] = {
    "mock": 0.05,
    "ollama": 45.0,
    "openai": 2.5,
    "gemini": 2.5,
}

COST_PER_JUDGE_METRIC_USD: dict[str, float] = {
    "mock": 0.0,
    "ollama": 0.0,
    "openai": 0.002,
    "gemini": 0.001,
}


@dataclass(slots=True)
class BudgetEstimate:
    case_count: int
    judge_metric_count: int
    estimated_judge_seconds: float
    estimated_cost_usd: float


def estimate_run_budget(
    case_count: int,
    metrics: list[str],
    judge_type: str,
) -> BudgetEstimate:
    judge_metric_count = 0
    for name in metrics:
        try:
            m = registry.get(name)
            if m.requires_judge:
                judge_metric_count += 1
        except KeyError:
            continue

    secs_per = SECONDS_PER_JUDGE_METRIC.get(judge_type, 10.0)
    cost_per = COST_PER_JUDGE_METRIC_USD.get(judge_type, 0.002)
    est_seconds = round(case_count * judge_metric_count * secs_per, 2)
    est_cost = round(case_count * judge_metric_count * cost_per, 4)
    return BudgetEstimate(
        case_count=case_count,
        judge_metric_count=judge_metric_count,
        estimated_judge_seconds=est_seconds,
        estimated_cost_usd=est_cost,
    )


def enforce_budget_guard(
    case_count: int,
    metrics: list[str],
    judge_type: str,
    is_demo: bool = False,
) -> BudgetEstimate:
    settings = get_settings()
    est = estimate_run_budget(case_count, metrics, judge_type)
    max_cases = settings.demo_max_cases if is_demo else settings.budget_max_cases

    if case_count > max_cases:
        raise APIError(
            400,
            "budget_exceeded",
            f"Run exceeds max case budget ({case_count} > {max_cases}). "
            f"Reduce dataset size or split the run.",
            details={
                "case_count": case_count,
                "max_cases": max_cases,
                "is_demo": is_demo,
            },
        )
    if est.estimated_judge_seconds > settings.budget_max_estimated_judge_seconds:
        raise APIError(
            400,
            "budget_exceeded",
            f"Estimated judge time ({est.estimated_judge_seconds:.0f}s) exceeds budget "
            f"({settings.budget_max_estimated_judge_seconds:.0f}s) for judge '{judge_type}'. "
            f"Reduce cases or judge metrics.",
            details={
                "estimated_judge_seconds": est.estimated_judge_seconds,
                "max_estimated_judge_seconds": settings.budget_max_estimated_judge_seconds,
                "judge_type": judge_type,
                "judge_metric_count": est.judge_metric_count,
            },
        )
    if est.estimated_cost_usd > settings.budget_max_estimated_cost_usd:
        raise APIError(
            400,
            "budget_exceeded",
            f"Estimated judge cost (${est.estimated_cost_usd:.4f}) exceeds budget "
            f"(${settings.budget_max_estimated_cost_usd:.2f}) for judge '{judge_type}'.",
            details={
                "estimated_cost_usd": est.estimated_cost_usd,
                "max_estimated_cost_usd": settings.budget_max_estimated_cost_usd,
                "judge_type": judge_type,
            },
        )
    return est
