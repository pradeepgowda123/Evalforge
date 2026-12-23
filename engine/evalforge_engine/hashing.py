"""Deterministic hashing utilities for configs and datasets."""

from __future__ import annotations

import hashlib
import json
from typing import Any


def compute_config_hash(config_data: dict[str, Any]) -> str:
    """Compute a deterministic SHA-256 hex digest for a run configuration."""
    payload = {k: v for k, v in config_data.items() if k != "config_hash"}
    canonical = json.dumps(payload, sort_keys=True, separators=(",", ":"), default=str)
    return hashlib.sha256(canonical.encode("utf-8")).hexdigest()[:16]


def compute_dataset_version(cases: list[dict[str, Any]]) -> str:
    """Compute a deterministic version hash over loaded dataset cases."""
    canonical = json.dumps(cases, sort_keys=True, separators=(",", ":"), default=str)
    return hashlib.sha256(canonical.encode("utf-8")).hexdigest()[:16]
