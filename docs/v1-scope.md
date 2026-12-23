# EvalForge v1 Scope

## In Scope (Prompt 1: Standalone Evaluation Engine)
- Framework-free Python 3.12 library (`engine/evalforge_engine/`) and `evalforge` CLI.
- Core contracts (`EvalCase`, `TargetOutput`, `MetricResult`, `Evidence`, `RunConfig`, `RunResult`).
- Dataset & target output IO (CSV, JSON, JSONL) with per-row error reporting.
- `Judge` abstraction with `MockJudge` (deterministic) and OpenAI / Gemini / Ollama adapters.
- Custom RAG & LLM metrics with claim-level evidence and versioned formulas.
- Target adapters: imported outputs, built-in LLM execution, external HTTP endpoint.
- Runner with bounded concurrency, streaming callbacks, aggregation, and failure grouping.
- Pure-logic run comparison and regression gating.
- JSON and Markdown reporting + CI-ready CLI.
- Human-labelled calibration dataset and agreement test.
- Optional RAGAS adapter behind a feature flag.

## Out of Scope (Deferred to Prompts 2 & 3)
- FastAPI HTTP server, REST endpoints, authentication.
- SQLAlchemy models, database migrations, persistent run storage.
- Celery / background worker queues.
- Web frontend / dashboard UI.
