"""Dataset and TargetOutput loaders with per-row validation."""

from __future__ import annotations

import csv
import json
from dataclasses import dataclass, field
from pathlib import Path
from typing import Any

from evalforge_engine.contracts import EvalCase, TargetOutput
from evalforge_engine.hashing import compute_dataset_version


@dataclass(slots=True)
class RowValidationError:
    """Validation error for a single row in an input file."""

    row_number: int
    reason: str
    raw: Any = None


@dataclass(slots=True)
class DatasetLoadResult:
    """Result of loading and validating a dataset file."""

    cases: list[EvalCase] = field(default_factory=list)
    errors: list[RowValidationError] = field(default_factory=list)
    dataset_version: str = ""


@dataclass(slots=True)
class OutputLoadResult:
    """Result of loading target outputs and joining them to EvalCases."""

    outputs_by_id: dict[str, TargetOutput] = field(default_factory=dict)
    errors: list[RowValidationError] = field(default_factory=list)
    unmatched_output_ids: list[str] = field(default_factory=list)
    missing_case_ids: list[str] = field(default_factory=list)


def _parse_list_field(value: Any, field_name: str) -> list[str]:
    if value is None or value == "":
        return []
    if isinstance(value, list):
        return [str(x) for x in value]
    if isinstance(value, str):
        stripped = value.strip()
        if stripped.startswith("["):
            parsed = json.loads(stripped)
            if not isinstance(parsed, list):
                raise ValueError(f"Field '{field_name}' JSON must be a list")
            return [str(x) for x in parsed]
        if "|" in stripped:
            return [part.strip() for part in stripped.split("|") if part.strip()]
        return [stripped]
    raise ValueError(f"Field '{field_name}' must be a list or string")


def _parse_dict_field(value: Any, field_name: str) -> dict[str, Any]:
    if value is None or value == "":
        return {}
    if isinstance(value, dict):
        return dict(value)
    if isinstance(value, str):
        parsed = json.loads(value)
        if not isinstance(parsed, dict):
            raise ValueError(f"Field '{field_name}' JSON must be an object")
        return parsed
    raise ValueError(f"Field '{field_name}' must be an object or JSON string")


def _iter_records(path: Path) -> list[tuple[int, dict[str, Any] | Exception]]:
    suffix = path.suffix.lower()
    if suffix == ".jsonl":
        records: list[tuple[int, dict[str, Any] | Exception]] = []
        with path.open("r", encoding="utf-8") as fh:
            for idx, line in enumerate(fh, start=1):
                stripped = line.strip()
                if not stripped:
                    continue
                try:
                    obj = json.loads(stripped)
                    if not isinstance(obj, dict):
                        records.append((idx, ValueError("JSONL row must be a JSON object")))
                    else:
                        records.append((idx, obj))
                except Exception as exc:
                    records.append((idx, exc))
        return records

    if suffix == ".json":
        with path.open("r", encoding="utf-8") as fh:
            data = json.load(fh)
        if not isinstance(data, list):
            raise ValueError("JSON dataset/output file must contain a top-level array")
        out: list[tuple[int, dict[str, Any] | Exception]] = []
        for idx, item in enumerate(data, start=1):
            if not isinstance(item, dict):
                out.append((idx, ValueError("JSON array element must be an object")))
            else:
                out.append((idx, item))
        return out

    if suffix == ".csv":
        out_csv: list[tuple[int, dict[str, Any] | Exception]] = []
        with path.open("r", encoding="utf-8", newline="") as fh:
            reader = csv.DictReader(fh)
            for idx, row in enumerate(reader, start=2):
                out_csv.append((idx, dict(row)))
        return out_csv

    raise ValueError(f"Unsupported file format '{suffix}'. Expected .jsonl, .json, or .csv")


def load_dataset(path: str | Path) -> DatasetLoadResult:
    """Load and validate EvalCase records from CSV, JSON, or JSONL."""
    file_path = Path(path)
    if not file_path.exists():
        raise FileNotFoundError(f"Dataset file not found: {file_path}")

    cases: list[EvalCase] = []
    errors: list[RowValidationError] = []
    seen_ids: set[str] = set()

    for row_num, record in _iter_records(file_path):
        if isinstance(record, Exception):
            errors.append(RowValidationError(row_number=row_num, reason=f"Parse error: {record}"))
            continue

        raw_id = record.get("id")
        raw_question = record.get("question")
        if raw_id is None or str(raw_id).strip() == "":
            errors.append(
                RowValidationError(row_number=row_num, reason="Missing required field 'id'", raw=record)
            )
            continue
        case_id = str(raw_id).strip()
        if case_id in seen_ids:
            errors.append(
                RowValidationError(
                    row_number=row_num,
                    reason=f"Duplicate case id '{case_id}'",
                    raw=record,
                )
            )
            continue
        if raw_question is None or str(raw_question).strip() == "":
            errors.append(
                RowValidationError(
                    row_number=row_num,
                    reason="Missing required field 'question'",
                    raw=record,
                )
            )
            continue

        try:
            context = _parse_list_field(record.get("context"), "context")
            expected_sources = _parse_list_field(record.get("expected_sources"), "expected_sources")
            metadata = _parse_dict_field(record.get("metadata"), "metadata")
            raw_ref = record.get("reference")
            reference = str(raw_ref) if raw_ref is not None and str(raw_ref) != "" else None
        except Exception as exc:
            errors.append(RowValidationError(row_number=row_num, reason=str(exc), raw=record))
            continue

        seen_ids.add(case_id)
        cases.append(
            EvalCase(
                id=case_id,
                question=str(raw_question),
                context=context,
                reference=reference,
                expected_sources=expected_sources,
                metadata=metadata,
            )
        )

    version = compute_dataset_version([c.to_dict() for c in cases])
    return DatasetLoadResult(cases=cases, errors=errors, dataset_version=version)


def _optional_float(val: Any, field_name: str) -> float | None:
    if val is None or val == "":
        return None
    try:
        return float(val)
    except (TypeError, ValueError) as exc:
        raise ValueError(f"Field '{field_name}' must be numeric") from exc


def _optional_int(val: Any, field_name: str) -> int | None:
    if val is None or val == "":
        return None
    try:
        return int(val)
    except (TypeError, ValueError) as exc:
        raise ValueError(f"Field '{field_name}' must be an integer") from exc


def load_target_outputs(
    path: str | Path,
    cases: list[EvalCase] | None = None,
) -> OutputLoadResult:
    """Load imported TargetOutputs from CSV, JSON, or JSONL and join to cases by id."""
    file_path = Path(path)
    if not file_path.exists():
        raise FileNotFoundError(f"Outputs file not found: {file_path}")

    outputs_by_id: dict[str, TargetOutput] = {}
    errors: list[RowValidationError] = []
    unmatched_ids: list[str] = []
    case_ids = {c.id for c in cases} if cases is not None else None

    for row_num, record in _iter_records(file_path):
        if isinstance(record, Exception):
            errors.append(RowValidationError(row_number=row_num, reason=f"Parse error: {record}"))
            continue

        raw_id = record.get("case_id") if record.get("case_id") is not None else record.get("id")
        if raw_id is None or str(raw_id).strip() == "":
            errors.append(
                RowValidationError(
                    row_number=row_num,
                    reason="Missing required field 'case_id' (or 'id')",
                    raw=record,
                )
            )
            continue
        case_id = str(raw_id).strip()

        try:
            retrieved_sources = _parse_list_field(
                record.get("retrieved_sources"), "retrieved_sources"
            )
            retrieved_context = _parse_list_field(
                record.get("retrieved_context"), "retrieved_context"
            )
            latency_ms = _optional_float(record.get("latency_ms"), "latency_ms")
            tokens = _optional_int(record.get("tokens"), "tokens")
            cost_usd = _optional_float(record.get("cost_usd"), "cost_usd")
        except Exception as exc:
            errors.append(RowValidationError(row_number=row_num, reason=str(exc), raw=record))
            continue

        raw_error = record.get("error")
        output = TargetOutput(
            case_id=case_id,
            answer=str(record.get("answer") or ""),
            retrieved_sources=retrieved_sources,
            retrieved_context=retrieved_context,
            latency_ms=latency_ms,
            tokens=tokens,
            cost_usd=cost_usd,
            trace_id=str(record["trace_id"]) if record.get("trace_id") not in (None, "") else None,
            error=str(raw_error) if raw_error not in (None, "") else None,
        )

        if case_ids is not None and case_id not in case_ids:
            unmatched_ids.append(case_id)
        outputs_by_id[case_id] = output

    missing_case_ids: list[str] = []
    if cases is not None:
        missing_case_ids = [c.id for c in cases if c.id not in outputs_by_id]

    return OutputLoadResult(
        outputs_by_id=outputs_by_id,
        errors=errors,
        unmatched_output_ids=unmatched_ids,
        missing_case_ids=missing_case_ids,
    )
