"""Framework-free core contracts for EvalForge."""

from __future__ import annotations

from dataclasses import asdict, dataclass, field
from typing import Any


@dataclass(slots=True)
class EvalCase:
    """A single evaluation test case."""

    id: str
    question: str
    context: list[str] = field(default_factory=list)
    reference: str | None = None
    expected_sources: list[str] = field(default_factory=list)
    metadata: dict[str, Any] = field(default_factory=dict)

    def to_dict(self) -> dict[str, Any]:
        return asdict(self)

    @classmethod
    def from_dict(cls, data: dict[str, Any]) -> EvalCase:
        return cls(
            id=str(data["id"]),
            question=str(data["question"]),
            context=[str(c) for c in (data.get("context") or [])],
            reference=str(data["reference"]) if data.get("reference") is not None else None,
            expected_sources=[str(s) for s in (data.get("expected_sources") or [])],
            metadata=dict(data.get("metadata") or {}),
        )


@dataclass(slots=True)
class TargetOutput:
    """Output produced by a target system for a given EvalCase."""

    case_id: str
    answer: str = ""
    retrieved_sources: list[str] = field(default_factory=list)
    retrieved_context: list[str] = field(default_factory=list)
    latency_ms: float | None = None
    tokens: int | None = None
    cost_usd: float | None = None
    trace_id: str | None = None
    error: str | None = None

    def to_dict(self) -> dict[str, Any]:
        return asdict(self)

    @classmethod
    def from_dict(cls, data: dict[str, Any]) -> TargetOutput:
        return cls(
            case_id=str(data["case_id"]),
            answer=str(data.get("answer") or ""),
            retrieved_sources=[str(s) for s in (data.get("retrieved_sources") or [])],
            retrieved_context=[str(c) for c in (data.get("retrieved_context") or [])],
            latency_ms=float(data["latency_ms"]) if data.get("latency_ms") is not None else None,
            tokens=int(data["tokens"]) if data.get("tokens") is not None else None,
            cost_usd=float(data["cost_usd"]) if data.get("cost_usd") is not None else None,
            trace_id=str(data["trace_id"]) if data.get("trace_id") is not None else None,
            error=str(data["error"]) if data.get("error") is not None else None,
        )


@dataclass(slots=True)
class Evidence:
    """Atomic evidence item supporting a metric score."""

    claim: str
    verdict: str
    source: str | None = None
    detail: str = ""

    def to_dict(self) -> dict[str, Any]:
        return asdict(self)

    @classmethod
    def from_dict(cls, data: dict[str, Any]) -> Evidence:
        return cls(
            claim=str(data.get("claim", "")),
            verdict=str(data.get("verdict", "")),
            source=str(data["source"]) if data.get("source") is not None else None,
            detail=str(data.get("detail", "")),
        )


@dataclass(slots=True)
class MetricResult:
    """Result of evaluating a single metric on an EvalCase + TargetOutput pair."""

    metric: str
    version: str
    score: float | None
    threshold: float
    passed: bool
    explanation: str
    evidence: list[Evidence] = field(default_factory=list)
    skipped: bool = False
    error: str | None = None
    judge_model: str | None = None
    judge_prompt_version: str | None = None
    metadata: dict[str, Any] = field(default_factory=dict)

    def to_dict(self) -> dict[str, Any]:
        d = asdict(self)
        return d

    @classmethod
    def from_dict(cls, data: dict[str, Any]) -> MetricResult:
        return cls(
            metric=str(data["metric"]),
            version=str(data["version"]),
            score=float(data["score"]) if data.get("score") is not None else None,
            threshold=float(data["threshold"]),
            passed=bool(data["passed"]),
            explanation=str(data.get("explanation", "")),
            evidence=[Evidence.from_dict(e) for e in (data.get("evidence") or [])],
            skipped=bool(data.get("skipped", False)),
            error=str(data["error"]) if data.get("error") is not None else None,
            judge_model=str(data["judge_model"]) if data.get("judge_model") is not None else None,
            judge_prompt_version=(
                str(data["judge_prompt_version"])
                if data.get("judge_prompt_version") is not None
                else None
            ),
            metadata=dict(data.get("metadata") or {}),
        )


@dataclass(slots=True)
class RunConfig:
    """Immutable snapshot of configuration used for an evaluation run."""

    dataset_path: str
    dataset_version: str
    target_name: str
    metrics: list[str]
    metric_versions: dict[str, str] = field(default_factory=dict)
    metric_thresholds: dict[str, float] = field(default_factory=dict)
    target_config: dict[str, Any] = field(default_factory=dict)
    judge_provider: str = "mock"
    judge_model: str = "mock-deterministic-v1"
    judge_prompt_version: str = "v1"
    concurrency: int = 1
    pricing_table: dict[str, dict[str, float]] = field(default_factory=dict)
    use_ragas: bool = False
    config_hash: str = ""

    def to_dict(self) -> dict[str, Any]:
        return asdict(self)

    @classmethod
    def from_dict(cls, data: dict[str, Any]) -> RunConfig:
        return cls(
            dataset_path=str(data.get("dataset_path", "")),
            dataset_version=str(data.get("dataset_version", "")),
            target_name=str(data.get("target_name", "")),
            metrics=[str(m) for m in (data.get("metrics") or [])],
            metric_versions={str(k): str(v) for k, v in (data.get("metric_versions") or {}).items()},
            metric_thresholds={
                str(k): float(v) for k, v in (data.get("metric_thresholds") or {}).items()
            },
            target_config=dict(data.get("target_config") or {}),
            judge_provider=str(data.get("judge_provider", "mock")),
            judge_model=str(data.get("judge_model", "mock-deterministic-v1")),
            judge_prompt_version=str(data.get("judge_prompt_version", "v1")),
            concurrency=int(data.get("concurrency", 1)),
            pricing_table=dict(data.get("pricing_table") or {}),
            use_ragas=bool(data.get("use_ragas", False)),
            config_hash=str(data.get("config_hash", "")),
        )


@dataclass(slots=True)
class CaseResult:
    """All metric results and failure classifications for a single EvalCase."""

    case_id: str
    case: EvalCase
    output: TargetOutput
    metrics: dict[str, MetricResult] = field(default_factory=dict)
    overall_passed: bool = True
    failure_types: list[str] = field(default_factory=list)

    def to_dict(self) -> dict[str, Any]:
        return {
            "case_id": self.case_id,
            "case": self.case.to_dict(),
            "output": self.output.to_dict(),
            "metrics": {k: v.to_dict() for k, v in self.metrics.items()},
            "overall_passed": self.overall_passed,
            "failure_types": list(self.failure_types),
        }

    @classmethod
    def from_dict(cls, data: dict[str, Any]) -> CaseResult:
        return cls(
            case_id=str(data["case_id"]),
            case=EvalCase.from_dict(data["case"]),
            output=TargetOutput.from_dict(data["output"]),
            metrics={
                str(k): MetricResult.from_dict(v)
                for k, v in (data.get("metrics") or {}).items()
            },
            overall_passed=bool(data.get("overall_passed", True)),
            failure_types=[str(f) for f in (data.get("failure_types") or [])],
        )


@dataclass(slots=True)
class MetricAggregate:
    """Summary statistics for one metric across a run."""

    metric: str
    version: str
    count: int
    evaluated_count: int
    skipped_count: int
    errored_count: int
    mean: float | None
    min: float | None
    max: float | None
    pass_rate: float | None
    distribution: dict[str, int] = field(default_factory=dict)

    def to_dict(self) -> dict[str, Any]:
        return asdict(self)

    @classmethod
    def from_dict(cls, data: dict[str, Any]) -> MetricAggregate:
        return cls(
            metric=str(data["metric"]),
            version=str(data["version"]),
            count=int(data["count"]),
            evaluated_count=int(data["evaluated_count"]),
            skipped_count=int(data["skipped_count"]),
            errored_count=int(data["errored_count"]),
            mean=float(data["mean"]) if data.get("mean") is not None else None,
            min=float(data["min"]) if data.get("min") is not None else None,
            max=float(data["max"]) if data.get("max") is not None else None,
            pass_rate=float(data["pass_rate"]) if data.get("pass_rate") is not None else None,
            distribution={str(k): int(v) for k, v in (data.get("distribution") or {}).items()},
        )


@dataclass(slots=True)
class FailureGroup:
    """Failures grouped by failure_type with suggested remediation."""

    failure_type: str
    count: int
    case_ids: list[str]
    suggested_improvement: str
    examples: list[dict[str, Any]] = field(default_factory=list)

    def to_dict(self) -> dict[str, Any]:
        return asdict(self)

    @classmethod
    def from_dict(cls, data: dict[str, Any]) -> FailureGroup:
        return cls(
            failure_type=str(data["failure_type"]),
            count=int(data["count"]),
            case_ids=[str(c) for c in (data.get("case_ids") or [])],
            suggested_improvement=str(data.get("suggested_improvement", "")),
            examples=list(data.get("examples") or []),
        )


@dataclass(slots=True)
class RunResult:
    """Complete evaluation run output including config, per-case results, and aggregates."""

    run_id: str
    timestamp: str
    config: RunConfig
    cases: list[CaseResult] = field(default_factory=list)
    aggregates: dict[str, MetricAggregate] = field(default_factory=dict)
    overall_score: float | None = None
    pass_rate: float = 0.0
    failures: list[FailureGroup] = field(default_factory=list)
    warnings: list[str] = field(default_factory=list)

    def to_dict(self) -> dict[str, Any]:
        return {
            "run_id": self.run_id,
            "timestamp": self.timestamp,
            "config": self.config.to_dict(),
            "cases": [c.to_dict() for c in self.cases],
            "aggregates": {k: v.to_dict() for k, v in self.aggregates.items()},
            "overall_score": self.overall_score,
            "pass_rate": self.pass_rate,
            "failures": [f.to_dict() for f in self.failures],
            "warnings": list(self.warnings),
        }

    @classmethod
    def from_dict(cls, data: dict[str, Any]) -> RunResult:
        return cls(
            run_id=str(data["run_id"]),
            timestamp=str(data["timestamp"]),
            config=RunConfig.from_dict(data["config"]),
            cases=[CaseResult.from_dict(c) for c in (data.get("cases") or [])],
            aggregates={
                str(k): MetricAggregate.from_dict(v)
                for k, v in (data.get("aggregates") or {}).items()
            },
            overall_score=(
                float(data["overall_score"]) if data.get("overall_score") is not None else None
            ),
            pass_rate=float(data.get("pass_rate", 0.0)),
            failures=[FailureGroup.from_dict(f) for f in (data.get("failures") or [])],
            warnings=[str(w) for w in (data.get("warnings") or [])],
        )
