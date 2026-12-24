"""Metrics catalog served directly from evalforge_engine registry."""

from __future__ import annotations

from typing import Any

from evalforge_engine import registry
from fastapi import APIRouter

router = APIRouter(prefix="/api/metrics", tags=["metrics"])


@router.get("")
async def list_metrics() -> dict[str, list[dict[str, Any]]]:
    items = []
    for meta in registry.list_metrics():
        items.append(meta.to_dict() if hasattr(meta, "to_dict") else {
            "name": meta.name,
            "version": meta.version,
            "description": meta.description,
            "default_threshold": meta.default_threshold,
            "higher_is_better": meta.higher_is_better,
            "requires_judge": meta.requires_judge,
            "required_inputs": list(meta.required_inputs),
        })
    return {"items": items}
