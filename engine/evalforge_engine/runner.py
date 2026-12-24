"""Evaluation runner: sequential & bounded concurrency, streaming, aggregation, failure grouping."""

from __future__ import annotations

import uuid
from collections import defaultdict
from concurrent.futures import ThreadPoolExecutor, as_completed
from datetime import datetime, timezone
from typing import Callable, Iterator

from evalforge_engine.contracts import (
    CaseResult,
    EvalCase,
    FailureGroup,
    MetricAggregate,
    MetricResult,
    RunConfig,
    RunResult,
)
from evalforge_engine.hashing import compute_config_hash, compute_dataset_version
from evalforge_engine.judge import Judge, MockJudge
from evalforge_engine.metrics import BaseMetric, DEFAULT_PRICING_TABLE, MetricContext, registry
from evalforge_engine.targets import TargetAdapter

FAILURE_SUGGESTIONS: dict[str, str] = {
    "target_error": "Inspect target endpoint/LLM connectivity, auth, timeouts, and payload schema.",
    "judge_error": "Check judge API key, rate limits, timeout, or malformed structured-JSON output.",
    "contradiction": "Tighten system prompt grounding instructions and verify context chunks do not conflict.",
    "unsupported_claim": "Instruct the model to abstain or cite only retrieved context; reduce temperature.",
    "missing_source": "Improve retriever recall (chunking, top_k, hybrid search, or query rewriting).",
    "irrelevant_context": "Add a reranker or raise similarity threshold to filter noisy retrieved chunks.",
    "wrong_answer": "Review prompt template, few-shot examples, and retrieval coverage against reference.",
}


def _classify_failures(output: str | None, metrics: dict[str, MetricResult]) -> list[str]:
    types: list[str] = []
    if output:
        types.append("target_error")

    for name, res in metrics.items():
        if res.error and res.error.startswith("judge_error"):
            if "judge_error" not in types:
                types.append("judge_error")
            continue
        if res.skipped or res.passed:
            continue

        if name in ("faithfulness", "hallucination_rate"):
            has_contra = any(ev.verdict == "contradicted" for ev in res.evidence)
            has_unsup = any(ev.verdict == "unsupported" for ev in res.evidence)
            if has_contra and "contradiction" not in types:
                types.append("contradiction")
            if has_unsup and "unsupported_claim" not in types:
                types.append("unsupported_claim")
            if not has_contra and not has_unsup and "unsupported_claim" not in types:
                types.append("unsupported_claim")
        elif name == "retrieval":
            if "missing_source" not in types:
                types.append("missing_source")
        elif name in ("context_precision", "context_recall"):
            if "irrelevant_context" not in types:
                types.append("irrelevant_context")
        elif name in ("answer_correctness", "answer_relevancy"):
            if "wrong_answer" not in types:
                types.append("wrong_answer")

    return types


def _bucket_distribution(scores: list[float]) -> dict[str, int]:
    buckets = {"0.0-0.2": 0, "0.2-0.4": 0, "0.4-0.6": 0, "0.6-0.8": 0, "0.8-1.0": 0}
    for s in scores:
        if s < 0.2:
            buckets["0.0-0.2"] += 1
        elif s < 0.4:
            buckets["0.2-0.4"] += 1
        elif s < 0.6:
            buckets["0.4-0.6"] += 1
        elif s < 0.8:
            buckets["0.6-0.8"] += 1
        else:
            buckets["0.8-1.0"] += 1
    return buckets


class EvalRunner:
    """Orchestrates dataset x target x metric-set evaluation."""

    def __init__(
        self,
        judge: Judge | None = None,
        thresholds: dict[str, float] | None = None,
        pricing_table: dict[str, dict[str, float]] | None = None,
        concurrency: int = 1,
        use_ragas: bool = False,
        top_k: int | None = None,
    ) -> None:
        self.judge = judge or MockJudge()
        self.thresholds = dict(thresholds or {})
        self.pricing_table = dict(pricing_table or DEFAULT_PRICING_TABLE)
        self.concurrency = max(1, concurrency)
        self.use_ragas = use_ragas
        self.top_k = top_k

    def _resolve_metrics(self, metric_names: list[str]) -> list[BaseMetric]:
        resolved = [registry.get(name) for name in metric_names]
        if self.use_ragas and "ragas:faithfulness" not in metric_names:
            resolved.append(registry.get("ragas:faithfulness"))
        return resolved

    def _evaluate_one_case(
        self,
        case: EvalCase,
        target: TargetAdapter,
        metrics: list[BaseMetric],
    ) -> CaseResult:
        output = target.generate(case)
        target_model = getattr(target, "model", None)
        ctx = MetricContext(
            judge=self.judge,
            thresholds=self.thresholds,
            pricing_table=self.pricing_table,
            target_model=target_model,
            top_k=self.top_k,
        )
        metric_results: dict[str, MetricResult] = {}
        for metric in metrics:
            res = metric.evaluate(case, output, ctx)
            metric_results[metric.name] = res

        failure_types = _classify_failures(output.error, metric_results)
        overall_passed = (output.error is None) and all(
            r.passed for r in metric_results.values() if not r.skipped
        )
        return CaseResult(
            case_id=case.id,
            case=case,
            output=output,
            metrics=metric_results,
            overall_passed=overall_passed,
            failure_types=failure_types,
        )

    def iter_run(
        self,
        cases: list[EvalCase],
        target: TargetAdapter,
        metric_names: list[str],
    ) -> Iterator[CaseResult]:
        """Yield CaseResults incrementally as each case completes."""
        metrics = self._resolve_metrics(metric_names)
        if self.concurrency == 1:
            for case in cases:
                yield self._evaluate_one_case(case, target, metrics)
            return

        with ThreadPoolExecutor(max_workers=self.concurrency) as pool:
            futures = {
                pool.submit(self._evaluate_one_case, case, target, metrics): idx
                for idx, case in enumerate(cases)
            }
            for fut in as_completed(futures):
                yield fut.result()

    def run(
        self,
        cases: list[EvalCase],
        target: TargetAdapter,
        metric_names: list[str],
        dataset_path: str = "",
        dataset_version: str | None = None,
        warnings: list[str] | None = None,
        on_case_complete: Callable[[CaseResult], None] | None = None,
    ) -> RunResult:
        """Execute a full evaluation run, returning RunResult with aggregates and failures."""
        metrics = self._resolve_metrics(metric_names)
        ds_version = dataset_version or compute_dataset_version([c.to_dict() for c in cases])

        config = RunConfig(
            dataset_path=dataset_path,
            dataset_version=ds_version,
            target_name=target.name,
            metrics=[m.name for m in metrics],
            metric_versions={m.name: m.version for m in metrics},
            metric_thresholds={
                m.name: self.thresholds.get(m.name, m.default_threshold) for m in metrics
            },
            target_config=target.config_snapshot(),
            judge_provider=self.judge.provider_name,
            judge_model=self.judge.model,
            judge_prompt_version=self.judge.prompt_version,
            concurrency=self.concurrency,
            pricing_table=self.pricing_table,
            use_ragas=self.use_ragas,
        )
        config.config_hash = compute_config_hash(config.to_dict())

        case_order = {c.id: idx for idx, c in enumerate(cases)}
        results: list[CaseResult] = []
        for cr in self.iter_run(cases, target, metric_names):
            results.append(cr)
            if on_case_complete is not None:
                on_case_complete(cr)

        results.sort(key=lambda r: case_order.get(r.case_id, 0))
        return summarize_case_results(
            config=config,
            results=results,
            metrics=metrics,
            thresholds=self.thresholds,
            warnings=warnings,
        )


def summarize_case_results(
    config: RunConfig,
    results: list[CaseResult],
    metrics: list[BaseMetric] | None = None,
    thresholds: dict[str, float] | None = None,
    warnings: list[str] | None = None,
    run_id: str | None = None,
) -> RunResult:
    """Aggregate per-case results and group failures using engine logic."""
    resolved_metrics = metrics if metrics is not None else [registry.get(n) for n in config.metrics]
    thresh_map = dict(thresholds or config.metric_thresholds or {})
    aggregates: dict[str, MetricAggregate] = {}
    quality_scores: list[float] = []

    for m in resolved_metrics:
        m_results = [r.metrics[m.name] for r in results if m.name in r.metrics]
        evaluated = [r for r in m_results if not r.skipped and r.score is not None]
        skipped = [r for r in m_results if r.skipped]
        errored = [r for r in m_results if r.error is not None]
        scores = [float(r.score) for r in evaluated if r.score is not None]

        mean_val = round(sum(scores) / len(scores), 4) if scores else None
        min_val = round(min(scores), 4) if scores else None
        max_val = round(max(scores), 4) if scores else None

        non_skipped = [r for r in m_results if not r.skipped]
        pass_rate = (
            round(sum(1 for r in non_skipped if r.passed) / len(non_skipped), 4)
            if non_skipped
            else None
        )

        aggregates[m.name] = MetricAggregate(
            metric=m.name,
            version=m.version,
            count=len(m_results),
            evaluated_count=len(evaluated),
            skipped_count=len(skipped),
            errored_count=len(errored),
            mean=mean_val,
            min=min_val,
            max=max_val,
            pass_rate=pass_rate,
            distribution=_bucket_distribution(scores),
        )
        if mean_val is not None:
            if m.name in ("latency", "cost"):
                thresh = thresh_map.get(m.name, m.default_threshold)
                norm = 1.0 if mean_val <= thresh else max(0.0, 1.0 - (mean_val - thresh) / max(1e-9, thresh))
                quality_scores.append(norm)
            else:
                quality_scores.append(mean_val if m.higher_is_better else (1.0 - mean_val))

    overall_score = (
        round(sum(quality_scores) / len(quality_scores), 4) if quality_scores else None
    )
    run_pass_rate = (
        round(sum(1 for r in results if r.overall_passed) / len(results), 4)
        if results
        else 0.0
    )

    grouped: dict[str, list[CaseResult]] = defaultdict(list)
    for cr in results:
        for ft in cr.failure_types:
            grouped[ft].append(cr)

    failures: list[FailureGroup] = []
    for ft in sorted(grouped.keys()):
        crs = grouped[ft]
        examples = [
            {
                "case_id": cr.case_id,
                "question": cr.case.question,
                "failed_metrics": [
                    name for name, mr in cr.metrics.items() if not mr.skipped and not mr.passed
                ],
            }
            for cr in crs[:3]
        ]
        failures.append(
            FailureGroup(
                failure_type=ft,
                count=len(crs),
                case_ids=[cr.case_id for cr in crs],
                suggested_improvement=FAILURE_SUGGESTIONS.get(
                    ft, "Inspect failed case evidence."
                ),
                examples=examples,
            )
        )

    return RunResult(
        run_id=run_id or f"run_{uuid.uuid4().hex[:12]}",
        timestamp=datetime.now(timezone.utc).isoformat(),
        config=config,
        cases=results,
        aggregates=aggregates,
        overall_score=overall_score,
        pass_rate=run_pass_rate,
        failures=failures,
        warnings=list(warnings or []),
    )
