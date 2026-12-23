# EvalForge Engine Architecture (v1)

## Core Invariant

Every evaluation in EvalForge follows a single framework-free contract:

```text
EvalCase + TargetOutput -> MetricResult + Evidence
```

- **`EvalCase`**: Input test case (`id`, `question`, `context[]`, `reference`, `expected_sources[]`, `metadata`).
- **`TargetOutput`**: System-under-test response (`case_id`, `answer`, `retrieved_sources[]`, `retrieved_context[]`, `latency_ms`, `tokens`, `cost_usd`, `trace_id`, `error`).
- **`MetricResult`**: Standardized output (`metric`, `version`, `score`, `threshold`, `passed`, `explanation`, `evidence[]`).
- **`Evidence`**: Atomic justification (`claim`, `verdict`, `source`, `detail`). A score without evidence is treated as a bug.

## Package Separation

The evaluation engine lives in `engine/evalforge_engine/` with its own `engine/pyproject.toml`. It has **zero** web (FastAPI), database (SQLAlchemy), or task-queue (Celery) dependencies. Future backend/frontend layers will import `evalforge_engine` as a library.

## Subsystems

1. **Contracts & Hashing (`contracts.py`, `hashing.py`)**: Typed dataclasses, JSON serialization, and deterministic SHA-256 config hashing for reproducibility.
2. **Dataset & Output IO (`io.py`)**: CSV, JSON, and JSONL loaders with per-row validation errors and unmatched output ID reporting.
3. **Judge Abstraction (`judge.py`)**: Structured-output `Judge` interface with timeout, exponential backoff retry, malformed-output handling, `MockJudge` (deterministic, rule-based), and real adapters (`OpenAIJudge`, `GeminiJudge`, `OllamaJudge`).
4. **Metrics (`metrics/`)**: Versioned `BaseMetric` + `MetricRegistry` covering Faithfulness, Hallucination Rate, Answer Correctness, Answer Relevancy, Context Precision, Context Recall, Retrieval (`recall@k`, `precision@k`, `hit@k`, `mrr`), Performance, and optional RAGAS cross-validation.
5. **Target Adapters (`targets.py`)**: `ImportedTargetAdapter`, `LLMTargetAdapter`, and `HTTPTargetAdapter` with per-case error isolation.
6. **Runner (`runner.py`)**: Sequential and bounded-concurrency execution with incremental per-case callbacks, metric aggregates, and failure grouping.
7. **Comparison & Regression (`compare.py`)**: Pure-logic metric delta computation, tolerance-based regression gates, and dataset/config mismatch checks.
8. **Reports & CLI (`reports.py`, `cli.py`)**: JSON + Markdown report generation and CI-ready CLI exit codes.
