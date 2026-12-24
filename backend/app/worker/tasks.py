"""Celery background tasks for incremental evaluation execution."""

from __future__ import annotations

import asyncio

from backend.app.core.database import reset_engine
from backend.app.worker.celery_app import celery_app


@celery_app.task(name="evalforge.execute_evaluation_run", bind=True)
def execute_evaluation_run_task(self, run_id: str) -> dict[str, str]:
    from backend.app.services.evaluation_service import execute_evaluation_run_async

    reset_engine()
    asyncio.run(execute_evaluation_run_async(run_id))
    return {"run_id": run_id, "status": "done"}
