# EvalForge Evaluation Platform (Engine + Backend)

EvalForge evaluates LLM and RAG pipelines using a framework-free Python 3.12 engine (`engine/evalforge_engine/`) wrapped by an async FastAPI + SQLAlchemy 2.0 + Alembic + PostgreSQL + Redis + Celery backend (`backend/`).

> **Warning on `MockJudge` (`judge_type=mock`)**:
> Real-world testing against TechVault (`qwen2.5:3b` + `bge-small`) showed `MockJudge` severely under-scores long paraphrased answers (`faithfulness` **0.00–0.11** vs **0.80–1.00** with real `ollama:qwen2.5:7b` judge).
> Every mock-judge run returned by the backend is explicitly labeled with `judge_type: "mock"` and a `warning` field. Never present mock scores as real LLM quality.

## Repository Layout

- **`engine/evalforge_engine/`**: Standalone evaluation engine (zero web/DB dependencies).
  - Extended in Prompt 2 with:
    - `HTTPTargetAdapter` list-of-dict dotted-path extraction (`citations.context`, `citations.document_name`), `static_payload`, and `latency_ms`/`tokens`/`cost_usd` mapping (for TechVault's `POST /api/v1/chat`).
    - `summarize_case_results` helper + `FAILURE_SUGGESTIONS` export so the backend worker reuses exact engine aggregation and failure grouping without duplicating logic.
- **`backend/`**: FastAPI + SQLAlchemy 2.0 async + Alembic + Celery worker.
  - 14 tenant-scoped tables (UUID PKs, timestamps, `organization_id`, JSONB `evidence` on PostgreSQL).
  - Auth (bcrypt, JWT, `admin`/`member`/`viewer` RBAC).
  - Encrypted API keys / headers at rest (Fernet), never returned or logged.
  - Budget guard enforced before queuing (`BUDGET_MAX_CASES`, `BUDGET_MAX_ESTIMATED_JUDGE_SECONDS`, `BUDGET_MAX_ESTIMATED_COST_USD`, `DEMO_MAX_CASES`).
  - Incremental per-case execution & persistence, cancel between cases, SSE progress stream.
- **`docker-compose.yml`**: `postgres`, `redis`, `backend`, `worker`.

## Local Setup & Docker Compose

```bash
cp .env.example .env
# Edit .env and set strong JWT_SECRET_KEY, ENCRYPTION_KEY, and POSTGRES_PASSWORD before starting.

# Full stack (Postgres + Redis + Backend + Celery worker)
docker compose up --build
```

The `backend` container runs:
```bash
alembic -c backend/alembic.ini upgrade head
python -m backend.app.services.seed
uvicorn backend.app.main:app --host 0.0.0.0 --port 8000
```

### Running Without Docker (Local Dev)

```bash
pip install -e ./engine[dev]
pip install -r backend/requirements.txt

# Migrations (uses DATABASE_URL from .env)
alembic -c backend/alembic.ini upgrade head

# Seed idempotent demo org/user/project + 5-case sample dataset v1 (MockJudge, no API keys)
python -m backend.app.services.seed

# API server
uvicorn backend.app.main:app --reload --port 8000

# Celery worker (separate terminal)
celery -A backend.app.worker.celery_app.celery_app worker --loglevel=info --concurrency=1
```

## Environment Variables (see `.env.example`)

| Variable | Default | Purpose |
| --- | --- | --- |
| `DATABASE_URL` | `postgresql+asyncpg://evalforge:evalforge@localhost:5432/evalforge` | Async SQLAlchemy DB URL |
| `REDIS_URL` | `redis://localhost:6379/0` | Celery broker & backend |
| `CELERY_TASK_ALWAYS_EAGER` | `false` | Run tasks inline (used by tests) |
| `JWT_SECRET_KEY` | *(dev placeholder — replace!)* | HS256 JWT signing key |
| `ENCRYPTION_KEY` | *(optional Fernet key)* | Encrypts target API keys/headers at rest |
| `CORS_ORIGINS` | `http://localhost:3000,http://localhost:5173` | Allowed frontend origins |
| `MAX_UPLOAD_BYTES` / `MAX_DATASET_ROWS` | `10MB` / `5000` | Dataset upload safety limits |
| `BUDGET_MAX_CASES` / `DEMO_MAX_CASES` | `20` / `5` | Per-run case caps |
| `BUDGET_MAX_ESTIMATED_JUDGE_SECONDS` | `1800` | Max estimated judge time (s) |
| `BUDGET_MAX_ESTIMATED_COST_USD` | `2.0` | Max estimated judge API cost |
| `OLLAMA_HOST` | `http://localhost:11434` | Local Ollama judge/target host |
| `OPENAI_API_KEY` / `GEMINI_API_KEY` | *(empty)* | Optional real provider keys (env only) |

## API Overview

- **Health & Metrics**: `GET /health`, `GET /health/db`, `GET /api/metrics` (from engine registry), `GET /api/presets/techvault`
- **Auth**: `POST /api/auth/register`, `POST /api/auth/login`, `GET /api/auth/me`
- **Projects**: `POST/GET /api/projects`, `GET/PATCH/DELETE /api/projects/{id}`
- **Datasets**: `POST /api/datasets/upload` (CSV/JSON/JSONL via engine loader, per-row errors), `GET /api/datasets`, `GET /api/datasets/{id}/versions`, `GET /api/datasets/versions/{version_id}/test-cases`, draft CRUD `POST/PATCH/DELETE /api/datasets/versions/{version_id}/test-cases`
- **Configs**: `POST/GET /api/model-configs`, `POST/GET /api/prompts` (versioned), `POST/GET /api/eval-configs`
- **Evaluations**: `POST /api/evaluations` (202 async), `GET /api/evaluations`, `GET /api/evaluations/{id}`, `GET /api/evaluations/{id}/results` (with evidence), `GET /api/evaluations/{id}/failures`, `POST /api/evaluations/{id}/cancel`, `GET /api/evaluations/{id}/events` (SSE progress)
- **Experiments & Alerts**: `POST /api/evaluations/{id}/baseline`, `POST /api/experiments/compare` (engine `compare_runs`), `GET /api/experiments`, `GET /api/alerts`

## Demo Curl Flow

```bash
# 1. Register (or login with seeded demo@evalforge.dev / demo-password-change-me)
TOKEN=$(curl -s -X POST http://localhost:8000/api/auth/register \
  -H "Content-Type: application/json" \
  -d '{"email":"dev@example.com","password":"StrongPassword123!","organization_name":"Acme"}' \
  | python -c "import sys,json; print(json.load(sys.stdin)['access_token'])")

# 2. Create project
PID=$(curl -s -X POST http://localhost:8000/api/projects \
  -H "Authorization: Bearer $TOKEN" -H "Content-Type: application/json" \
  -d '{"name":"TechVault Eval"}' \
  | python -c "import sys,json; print(json.load(sys.stdin)['id'])")

# 3. Upload dataset (returns per-row validation errors if any)
VID=$(curl -s -X POST http://localhost:8000/api/datasets/upload \
  -H "Authorization: Bearer $TOKEN" \
  -F "project_id=$PID" -F "name=k8s_demo" \
  -F "file=@datasets/sample/rag_basics.jsonl" \
  | python -c "import sys,json; print(json.load(sys.stdin)['version']['id'])")

# 4. Start evaluation (MockJudge, imported outputs — labelled judge_type=mock + warning)
curl -s -X POST http://localhost:8000/api/evaluations \
  -H "Authorization: Bearer $TOKEN" -H "Content-Type: application/json" \
  -d "{\"project_id\":\"$PID\",\"dataset_version_id\":\"$VID\",\"metrics\":[\"retrieval\",\"faithfulness\"],\"judge\":{\"judge_type\":\"mock\"},\"imported_outputs\":[{\"case_id\":\"rag-01\",\"answer\":\"RAG combines retrieval and generation.\",\"retrieved_sources\":[\"doc-rag-intro\"],\"retrieved_context\":[\"RAG combines information retrieval with text generation.\"]}]}"

# 5. Stream SSE progress / inspect results / failures
curl -N -H "Authorization: Bearer $TOKEN" http://localhost:8000/api/evaluations/<RUN_ID>/events
curl -s -H "Authorization: Bearer $TOKEN" http://localhost:8000/api/evaluations/<RUN_ID>/results
curl -s -H "Authorization: Bearer $TOKEN" http://localhost:8000/api/evaluations/<RUN_ID>/failures
```

## TechVault External HTTP Target Preset

Available at `GET /api/presets/techvault` (source: [techvault_chat.json](backend/app/presets/techvault_chat.json)):

```json
{
  "name": "TechVault Chat API (POST /api/v1/chat)",
  "target_type": "http",
  "provider": "http",
  "endpoint_url": "http://localhost:8000/api/v1/chat",
  "static_payload": {
    "strategy": "basic",
    "user_id": "evalforge",
    "role": "it_support",
    "department": "it"
  },
  "field_mapping": {
    "answer": "answer",
    "sources": "citations.document_name",
    "context": "citations.context",
    "latency_ms": "metadata.latency_ms",
    "tokens": "metadata.token_usage.total_tokens",
    "cost_usd": "metadata.token_usage.estimated_cost_usd"
  }
}
```

## Running Tests

```bash
# Engine tests (24 total: 22 original + 2 Prompt 2 extensions)
pytest tests -q

# Backend integration tests
pytest backend/tests -q
```
