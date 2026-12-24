"""EvalForge standalone LLM & RAG evaluation engine."""

from evalforge_engine.compare import (
    ComparisonMismatchError,
    ComparisonResult,
    MetricDelta,
    NewlyFailedCase,
    compare_runs,
)
from evalforge_engine.contracts import (
    CaseResult,
    EvalCase,
    Evidence,
    FailureGroup,
    MetricAggregate,
    MetricResult,
    RunConfig,
    RunResult,
    TargetOutput,
)
from evalforge_engine.hashing import compute_config_hash, compute_dataset_version
from evalforge_engine.io import (
    DatasetLoadResult,
    OutputLoadResult,
    RowValidationError,
    load_dataset,
    load_target_outputs,
)
from evalforge_engine.judge import (
    GeminiJudge,
    Judge,
    JudgeExecutionError,
    JudgeResponse,
    MockJudge,
    OllamaJudge,
    OpenAIJudge,
    build_judge,
)
from evalforge_engine.metrics import BaseMetric, MetricContext, MetricRegistry, register_metric, registry
from evalforge_engine.reports import (
    export_json,
    export_markdown,
    load_run_result,
    render_comparison_summary,
    render_markdown,
)
from evalforge_engine.runner import FAILURE_SUGGESTIONS, EvalRunner, summarize_case_results
from evalforge_engine.targets import (
    HTTPTargetAdapter,
    ImportedTargetAdapter,
    LLMTargetAdapter,
    TargetAdapter,
)

__all__ = [
    "BaseMetric",
    "CaseResult",
    "ComparisonMismatchError",
    "ComparisonResult",
    "DatasetLoadResult",
    "EvalCase",
    "EvalRunner",
    "Evidence",
    "FAILURE_SUGGESTIONS",
    "FailureGroup",
    "GeminiJudge",
    "HTTPTargetAdapter",
    "ImportedTargetAdapter",
    "Judge",
    "JudgeExecutionError",
    "JudgeResponse",
    "LLMTargetAdapter",
    "MetricAggregate",
    "MetricContext",
    "MetricDelta",
    "MetricRegistry",
    "MetricResult",
    "MockJudge",
    "NewlyFailedCase",
    "OllamaJudge",
    "OpenAIJudge",
    "OutputLoadResult",
    "RowValidationError",
    "RunConfig",
    "RunResult",
    "TargetAdapter",
    "TargetOutput",
    "build_judge",
    "compare_runs",
    "compute_config_hash",
    "compute_dataset_version",
    "export_json",
    "export_markdown",
    "load_dataset",
    "load_run_result",
    "load_target_outputs",
    "register_metric",
    "registry",
    "render_comparison_summary",
    "render_markdown",
    "summarize_case_results",
]
