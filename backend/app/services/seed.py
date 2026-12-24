"""Idempotent seed script: demo org, user, project, sample dataset v1 (mock judge, no API keys)."""

from __future__ import annotations

import asyncio
from pathlib import Path

from sqlalchemy import select

from backend.app.core.config import get_settings
from backend.app.core.database import get_session_factory
from backend.app.core.security import hash_password
from backend.app.models import Dataset, EvaluationConfig, Organization, Project, User
from backend.app.services.dataset_service import upload_dataset_file

SAMPLE_DATASET = Path(__file__).resolve().parents[3] / "datasets" / "sample" / "rag_basics.jsonl"


async def run_seed() -> dict[str, str]:
    settings = get_settings()
    factory = get_session_factory()
    async with factory() as db:
        existing_user = (
            await db.execute(select(User).where(User.email == settings.seed_demo_email.lower()))
        ).scalar_one_or_none()
        if existing_user is not None:
            return {"status": "already_seeded", "user_email": existing_user.email, "org_id": existing_user.organization_id}

        org = Organization(name=settings.seed_demo_org_name, slug="evalforge-demo-org")
        db.add(org)
        await db.flush()

        user = User(
            organization_id=org.id,
            email=settings.seed_demo_email.lower(),
            full_name="Demo Admin",
            password_hash=hash_password(settings.seed_demo_password),
            role="admin",
            is_active=True,
        )
        db.add(user)
        await db.flush()

        project = Project(
            organization_id=org.id,
            name="RAG Basics Demo",
            description="Seeded demo project using MockJudge (no API keys required).",
            created_by=user.id,
        )
        db.add(project)
        await db.flush()

        eval_cfg = EvaluationConfig(
            organization_id=org.id,
            project_id=project.id,
            name="Default MockJudge Evaluation",
            metrics=["faithfulness", "answer_correctness", "answer_relevancy", "retrieval"],
            metric_thresholds={},
            judge_type="mock",
            judge_model="mock-deterministic-v1",
            judge_prompt_version="v1",
        )
        db.add(eval_cfg)
        await db.commit()

        if SAMPLE_DATASET.exists():
            lines = [ln for ln in SAMPLE_DATASET.read_text(encoding="utf-8").splitlines() if ln.strip()]
            small_sample = "\n".join(lines[: settings.demo_max_cases]).encode("utf-8")
            await upload_dataset_file(
                db=db,
                user=user,
                project_id=project.id,
                name="rag_basics_demo",
                description="Small 5-case sample dataset (v1) for demo runs.",
                filename="rag_basics_demo.jsonl",
                content=small_sample,
                is_draft=False,
            )

        return {
            "status": "seeded",
            "user_email": user.email,
            "org_id": org.id,
            "project_id": project.id,
        }


if __name__ == "__main__":
    result = asyncio.run(run_seed())
    print(result)
