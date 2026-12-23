"""Tests for core contracts, config hashing, and dataset/output IO validation."""

from __future__ import annotations

import json
from pathlib import Path

from evalforge_engine.contracts import EvalCase, Evidence, MetricResult, RunConfig, TargetOutput
from evalforge_engine.hashing import compute_config_hash
from evalforge_engine.io import load_dataset, load_target_outputs


def test_contract_roundtrip_and_config_hash() -> None:
    case = EvalCase(
        id="c1",
        question="What is RAG?",
        context=["RAG combines retrieval and generation."],
        reference="RAG combines retrieval and generation.",
        expected_sources=["doc1"],
        metadata={"topic": "rag"},
    )
    assert EvalCase.from_dict(case.to_dict()) == case

    out = TargetOutput(
        case_id="c1",
        answer="RAG combines retrieval and generation.",
        retrieved_sources=["doc1"],
        retrieved_context=["RAG combines retrieval and generation."],
        latency_ms=120.5,
        tokens=50,
        cost_usd=0.0001,
        trace_id="tr-1",
    )
    assert TargetOutput.from_dict(out.to_dict()) == out

    mr = MetricResult(
        metric="faithfulness",
        version="1.0.0",
        score=1.0,
        threshold=0.75,
        passed=True,
        explanation="All claims supported.",
        evidence=[Evidence(claim="RAG combines...", verdict="supported", source="doc1", detail="ok")],
    )
    assert MetricResult.from_dict(mr.to_dict()) == mr

    cfg1 = RunConfig(dataset_path="d.jsonl", dataset_version="v1", target_name="imported", metrics=["faithfulness"])
    cfg2 = RunConfig(dataset_path="d.jsonl", dataset_version="v1", target_name="imported", metrics=["faithfulness"])
    assert compute_config_hash(cfg1.to_dict()) == compute_config_hash(cfg2.to_dict())


def test_dataset_per_row_validation_jsonl_json_csv(tmp_path: Path) -> None:
    # JSONL with one bad JSON line, one missing question, one duplicate id, two valid rows
    jsonl_path = tmp_path / "cases.jsonl"
    jsonl_path.write_text(
        "\n".join(
            [
                '{"id": "c1", "question": "Q1", "context": ["ctx1"], "expected_sources": ["s1"]}',
                "{bad json",
                '{"id": "c2"}',
                '{"id": "c1", "question": "Duplicate"}',
                '{"id": "c3", "question": "Q3", "reference": "R3"}',
            ]
        ),
        encoding="utf-8",
    )
    res = load_dataset(jsonl_path)
    assert [c.id for c in res.cases] == ["c1", "c3"]
    assert len(res.errors) == 3
    assert [e.row_number for e in res.errors] == [2, 3, 4]

    # JSON array
    json_path = tmp_path / "cases.json"
    json_path.write_text(
        json.dumps([{"id": "j1", "question": "JQ1"}, {"id": "", "question": "Missing ID"}]),
        encoding="utf-8",
    )
    jres = load_dataset(json_path)
    assert [c.id for c in jres.cases] == ["j1"]
    assert len(jres.errors) == 1
    assert jres.errors[0].row_number == 2

    # CSV
    csv_path = tmp_path / "cases.csv"
    csv_path.write_text(
        "id,question,context,expected_sources\n"
        "v1,What is AI?,ctxA|ctxB,s1|s2\n"
        ",No ID,ctxC,s3\n",
        encoding="utf-8",
    )
    cres = load_dataset(csv_path)
    assert len(cres.cases) == 1
    assert cres.cases[0].context == ["ctxA", "ctxB"]
    assert len(cres.errors) == 1
    assert cres.errors[0].row_number == 3


def test_load_target_outputs_unmatched_and_missing(tmp_path: Path) -> None:
    cases = [EvalCase(id="c1", question="Q1"), EvalCase(id="c2", question="Q2")]
    out_path = tmp_path / "outputs.jsonl"
    out_path.write_text(
        "\n".join(
            [
                '{"case_id": "c1", "answer": "A1"}',
                '{"case_id": "ghost-99", "answer": "Unmatched"}',
                '{"case_id": "c3", "latency_ms": "not_a_number"}',
            ]
        ),
        encoding="utf-8",
    )
    res = load_target_outputs(out_path, cases)
    assert "c1" in res.outputs_by_id
    assert res.unmatched_output_ids == ["ghost-99"]
    assert res.missing_case_ids == ["c2"]
    assert len(res.errors) == 1
    assert res.errors[0].row_number == 3
