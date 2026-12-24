# EvalForge — LLM & RAG Evaluation Platform

EvalForge evaluates LLM and RAG pipelines with claim-level evidence, immutable dataset versioning, async execution, run comparison, and regression alerting.

```mermaid
flowchart LR
    UI["React + Vite + TS Frontend"] -->|REST + SSE| API["FastAPI Backend"]
    API --> PG["PostgreSQL (14 tables, JSONB evidence)"]
    API --> REDIS["Redis Broker"]
    REDIS --> WORKER["Celery Worker"]
    WORKER --> ENGINE["evalforge_engine (standalone)"]
    WORKER --> PG
    ENGINE --> TARGET["Imported / LLM / HTTP (TechVault)"]
    ENGINE --> JUDGE["Judge: Mock / Ollama / OpenAI / Gemini"]
```

> **Important — `MockJudge` (`judge_type=mock`)**:
> Real-world testing against **TechVault** (`qwen2.5:3b` + `BAAI/bge-small-en-v1.5`) showed `MockJudge` severely under-scores long paraphrased answers (`faithfulness` **0.00–0.11** vs **0.80–1.00** with real `ollama:qwen2.5:7b` judge).
> The backend and UI explicitly label every mock run with `judge_type: "mock"` and a **"Mock judge — not real quality"** banner. Never present mock scores as real LLM quality.

---

## Repository Layout

- **`engine/evalforge_engine/`**: Framework-free Python 3.12 evaluation engine (zero web/DB deps).
- **`backend/`**: FastAPI, Pydantic v2, SQLAlchemy 2.0 async, Alembic, Celery worker, bcrypt/JWT auth, Fernet secret encryption, budget guard, SSE progress stream.
- **`frontend/`**: React 18, TypeScript, Vite, Tailwind CSS, Recharts, React Router, TanStack Query.
- **`.github/workflows/ci.yml`**: CI pipeline running engine + backend pytest and frontend typecheck + production build.

---

## Setup

### Docker Compose (Postgres + Redis + Backend + Worker + Frontend)

> Note: Docker was **not** installed on the dev host where this repo was built, so `docker-compose.yml` was validated statically; run the commands below on a Docker-enabled host.

```bash
cp .env.example .env
# Edit .env and set strong JWT_SECRET_KEY, ENCRYPTION_KEY, and POSTGRES_PASSWORD.
docker compose up --build
```

- Frontend: `http://localhost:5173`
- Backend API & Swagger: `http://localhost:8000/docs`

### Local demo without Docker (Windows + Linux)

The default `.env.example` targets PostgreSQL + Celery/Redis for Docker Compose. For a local demo without Docker, use SQLite and eager in-process task execution (`CELERY_TASK_ALWAYS_EAGER=true`):

**1. Install engine + backend dependencies:**
```bash
pip install -e ./engine[dev]
pip install -r backend/requirements.txt
```

**2. Create `.env` and switch to SQLite + eager tasks:**
- Linux / macOS:
  ```bash
  cp .env.example .env
  ```
- Windows PowerShell:
  ```powershell
  Copy-Item .env.example .env
  ```

Update these two lines in `.env`:
```env
DATABASE_URL=sqlite+aiosqlite:///./evalforge.db
CELERY_TASK_ALWAYS_EAGER=true
```

**3. Run migrations, seed demo data, and start the backend (port 8000):**
```bash
python -m alembic -c backend/alembic.ini upgrade head
python -m backend.app.services.seed
python -m uvicorn backend.app.main:app --reload --port 8000
```

**4. Start the frontend (separate terminal, port 5173):**
- Linux / macOS:
  ```bash
  cd frontend
  npm install
  npm run dev
  ```
- Windows PowerShell (use `npm.cmd` because `npm.ps1` is often blocked by execution policy):
  ```powershell
  cd frontend
  npm.cmd install
  npm.cmd run dev
  ```

**5. Sign in** at `http://localhost:5173/login`:
- Email: `demo@evalforge.dev`
- Password: `demo-password-change-me`

---

### Combined TechVault + EvalForge Local Demo

Run all services on non-clashing ports:
- **Ollama**: `http://localhost:11434` (`qwen2.5:3b` for TechVault, `qwen2.5:7b` for EvalForge judge)
- **TechVault backend**: `http://localhost:8001` (preset points to `http://localhost:8001/api/v1/chat`)
- **EvalForge backend**: `http://localhost:8000`
- **EvalForge frontend**: `http://localhost:5173`

---

## Demo Flow (MockJudge, Zero API Keys)

1. Open `http://localhost:5173/login` and sign in with `demo@evalforge.dev` / `demo-password-change-me` (configured via `SEED_DEMO_PASSWORD` in `.env`).
2. Open **Datasets**, inspect the seeded `rag_basics_demo` (`rag-01..rag-05`), or drag-and-drop a CSV/JSON/JSONL file (malformed rows display per-row validation errors without failing valid rows).
3. Go to **New Run**, choose the dataset version, target type (**Imported outputs** -> click **Load sample outputs** for instant `rag-01..rag-05` demo data, or **Load TechVault preset** for `http://localhost:8001/api/v1/chat`), metrics, and judge (`mock` for instant demo; `ollama` shows CPU time estimate).
4. Watch **Run Detail** progress (SSE with auto-reconnect + polling fallback), inspect the **Mock judge — not real quality** banner, click any failed row to open the code-review-style **Failure Analysis drawer** with claim-by-claim evidence.
5. In **Experiments**, compare two completed runs (deltas table + grouped bar chart) and view automatically created **Regression Alerts**.

---

## Metric Definitions

| Metric | Version | Type | Default Threshold | Formula / Definition |
| --- | --- | --- | --- | --- |
| `faithfulness` | `1.0.0` | Judge | `>= 0.75` | `max(0.0, (supported - 0.5 * contradicted) / total_claims)` |
| `hallucination_rate` | `1.0.0` | Judge | `<= 0.25` | `(unsupported + contradicted) / total_claims` |
| `answer_correctness` | `1.0.0` | Judge | `>= 0.70` | `max(0.0, (matched - 0.5 * wrong) / (matched + missing + wrong))` |
| `answer_relevancy` | `1.0.0` | Judge | `>= 0.70` | Fraction of claims addressing the question + overlap |
| `context_precision` | `1.0.0` | Judge | `>= 0.70` | `relevant_chunks / total_chunks` |
| `context_recall` | `1.0.0` | Judge | `>= 0.70` | `supported_reference_points / total_reference_points` |
| `retrieval` | `1.0.0` | Deterministic | `>= 0.80` | Primary `recall@k` plus `precision@k`, `hit@k`, `mrr` |
| `performance` | `1.0.0` | Deterministic | `>= 0.70` | Latency + cost budget compliance |
| `ragas:faithfulness` | `0.1.0-adapter` | Optional | `>= 0.75` | Optional RAGAS cross-validation |

---

## API Overview

- **Health & Registry**: `GET /health`, `GET /health/db`, `GET /api/metrics`, `GET /api/presets/techvault`
- **Auth**: `POST /api/auth/register`, `POST /api/auth/login`, `GET /api/auth/me`
- **Projects**: `POST/GET /api/projects`, `GET/PATCH/DELETE /api/projects/{id}`
- **Datasets**: `POST /api/datasets/upload`, `GET /api/datasets`, `GET /api/datasets/{id}/versions`, `GET/POST/PATCH/DELETE /api/datasets/versions/{version_id}/test-cases`
- **Configs**: `POST/GET /api/model-configs`, `POST/GET /api/prompts`, `POST/GET /api/eval-configs`
- **Evaluations**: `POST /api/evaluations` (202 async), `GET /api/evaluations`, `GET /api/evaluations/{id}`, `/results`, `/failures`, `/cancel`, `/events` (SSE)
- **Experiments & Alerts**: `POST /api/evaluations/{id}/baseline`, `POST /api/experiments/compare`, `GET /api/experiments`, `GET /api/alerts`

---

## Tests & Build

```bash
# Engine + Backend tests (38 tests: 24 engine + 14 backend)
pytest tests backend/tests -p no:logging -q

# Frontend typecheck & production build
cd frontend
npm run typecheck
npm run build
```

---

## Honest Limitations & Roadmap

- **Judge reliability & speed**: Local `ollama:qwen2.5:7b` on 100% CPU took ~2 min/case across 3 judge metrics; use GPU or hosted API judges for large suites.
- **`MockJudge` weakness**: Deterministic rule-based matching under-scores paraphrased real answers. Treat it only for pipeline/CI smoke testing.
- **SSE reconnect**: Backend closes `/events` after ~90s; the frontend auto-reconnects with backoff and falls back to polling.
- **Docker untested on dev host**: `docker` was unavailable in the local Windows dev environment; run `docker compose up --build` in CI/Docker host to verify container networking end to end.
- **Roadmap**: Human annotation UI for judge calibration, scheduled regression runs, webhook/Slack alert delivery, RBAC team invitations, streaming token-level cost telemetry.
