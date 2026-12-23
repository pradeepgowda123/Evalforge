# EvalForge Evaluation Engine (v1)

A standalone, framework-free Python 3.12 library and CI-ready CLI for evaluating LLM and RAG pipelines.

## Architecture

Every evaluation preserves a single framework-free invariant:

```text
EvalCase + TargetOutput -> MetricResult + Evidence
```

- **`engine/evalforge_engine/`**: Zero web/database dependencies (no FastAPI, SQLAlchemy, or Celery).
- **`contracts.py` & `hashing.py`**: `EvalCase`, `TargetOutput`, `MetricResult`, `Evidence`, `RunConfig`, `RunResult`, and deterministic SHA-256 config/dataset hashing.
- **`io.py`**: CSV, JSON, and JSONL loaders with per-row validation errors and unmatched output ID reporting.
- **`judge.py`**: `Judge` interface with structured JSON output, timeouts, exponential backoff retries, deterministic `MockJudge`, and real `OpenAIJudge`, `GeminiJudge`, and `OllamaJudge` adapters.
- **`metrics/`**: Versioned `BaseMetric` + `MetricRegistry` + built-in custom metrics + optional `ragas:faithfulness` cross-validation adapter.
- **`targets.py`**: `ImportedTargetAdapter`, `LLMTargetAdapter`, and `HTTPTargetAdapter` with per-case error isolation.
- **`runner.py`**: Sequential and bounded-concurrency execution, incremental `iter_run` / `on_case_complete` streaming, metric aggregates, and failure grouping.
- **`compare.py`**: Pure-logic metric delta comparison, tolerance-based regression gates, and dataset/config mismatch checks.
- **`reports.py` & `cli.py`**: JSON + Markdown report exporters and `evalforge` CLI.

## Metric Definitions & Formulas

| Metric | Version | Type | Default Threshold | Formula |
| --- | --- | --- | --- | --- |
| `faithfulness` | `1.0.0` | Judge | `>= 0.75` | `max(0.0, (supported - 0.5 * contradicted) / total_claims)` |
| `hallucination_rate` | `1.0.0` | Judge | `<= 0.25` | `(unsupported + contradicted) / total_claims` |
| `answer_correctness` | `1.0.0` | Judge | `>= 0.70` | `max(0.0, (matched - 0.5 * wrong) / (matched + missing + wrong))` |
| `answer_relevancy` | `1.0.0` | Judge | `>= 0.70` | `0.6 * min(1, q_overlap / 0.5) + 0.4 * (relevant_claims / total_claims)` |
| `context_precision` | `1.0.0` | Judge | `>= 0.70` | `relevant_chunks / total_chunks` |
| `context_recall` | `1.0.0` | Judge | `>= 0.70` | `supported_reference_points / total_reference_points` |
| `retrieval` | `1.0.0` | Deterministic | `>= 0.80` | Primary `recall@k`, plus `precision@k`, `hit@k`, `mrr` |
| `performance` | `1.0.0` | Deterministic | `>= 0.70` | Mean budget compliance across `latency_ms` and `cost_usd` |
| `ragas:faithfulness` | `0.1.0-adapter` | Optional (`--use-ragas`) | `>= 0.75` | Delegates to `ragas.metrics.faithfulness` when installed |

## Installation

```bash
pip install -e ./engine[dev]
```

## CLI Usage

```bash
# List all registered metrics
evalforge metrics

# Run evaluation with MockJudge and imported outputs
evalforge run \
  --dataset datasets/sample/rag_basics.jsonl \
  --outputs datasets/sample/rag_basics_outputs.jsonl \
  --metrics faithfulness,hallucination_rate,retrieval,answer_correctness \
  --out artifacts/candidate.json \
  --md artifacts/candidate.md

# Compare candidate against baseline (exits non-zero on regression)
evalforge compare artifacts/baseline.json artifacts/candidate.json --tolerance 0.02
```

## Mock vs Real Judge Setup

- **Mock mode (`--judge mock`, default)**: Deterministic, rule-based, zero-cost, no API key required.
- **OpenAI (`--judge openai`)**: Set `OPENAI_API_KEY` (and optional `OPENAI_BASE_URL`).
- **Gemini (`--judge gemini`)**: Set `GEMINI_API_KEY` or `GOOGLE_API_KEY`.
- **Ollama (`--judge ollama`)**: Set `OLLAMA_HOST` (defaults to `http://localhost:11434`).

## Adding a Custom Metric

```python
from evalforge_engine import BaseMetric, EvalCase, Evidence, MetricContext, MetricResult, TargetOutput, register_metric

@register_metric
class ConcisenessMetric(BaseMetric):
    name = "conciseness"
    version = "1.0.0"
    description = "Checks that answers stay under a word budget."
    default_threshold = 0.8
    required_inputs = ("answer",)

    def _compute(self, case: EvalCase, output: TargetOutput, ctx: MetricContext, threshold: float) -> MetricResult:
        words = len(output.answer.split())
        score = 1.0 if words <= 50 else max(0.0, 1.0 - (words - 50) / 50)
        return MetricResult(
            metric=self.name,
            version=self.version,
            score=round(score, 4),
            threshold=threshold,
            passed=self.check_passed(score, threshold),
            explanation=f"Answer length is {words} words.",
            evidence=[Evidence(claim="word_count", verdict="pass" if score >= threshold else "verbose", detail=f"{words} words")],
        )
```
