"""Tests for comparison, regression gating, reports, and CLI exit codes."""

from __future__ import annotations

import json
from pathlib import Path

from evalforge_engine.cli import main as cli_main
from evalforge_engine.compare import compare_runs
from evalforge_engine.contracts import EvalCase, TargetOutput
from evalforge_engine.judge import MockJudge
from evalforge_engine.reports import export_json, export_markdown, load_run_result
from evalforge_engine.runner import EvalRunner
from evalforge_engine.targets import ImportedTargetAdapter


def test_compare_and_regression_gate(tmp_path: Path) -> None:
    cases = [
        EvalCase(
            id="c1",
            question="What is RAG?",
            context=["RAG combines information retrieval with text generation."],
            expected_sources=["doc1"],
        )
    ]
    base_out = {
        "c1": TargetOutput(
            case_id="c1",
            answer="RAG combines information retrieval with text generation.",
            retrieved_sources=["doc1"],
            retrieved_context=cases[0].context,
        )
    }
    cand_out = {
        "c1": TargetOutput(
            case_id="c1",
            answer="RAG combines retrieval and generation. It always guarantees correct answers.",
            retrieved_sources=["doc-bad"],
            retrieved_context=cases[0].context,
        )
    }
    runner = EvalRunner(judge=MockJudge())
    base_run = runner.run(cases, ImportedTargetAdapter(base_out), ["faithfulness", "retrieval"])
    cand_run = runner.run(cases, ImportedTargetAdapter(cand_out), ["faithfulness", "retrieval"])

    comp = compare_runs(base_run, cand_run, tolerance=0.02)
    assert comp.passed is False
    assert "faithfulness" in comp.dropped_metrics
    assert "retrieval" in comp.dropped_metrics
    assert len(comp.newly_failed_cases) == 1
    assert comp.newly_failed_cases[0].case_id == "c1"

    base_file = export_json(base_run, tmp_path / "base.json")
    cand_file = export_json(cand_run, tmp_path / "cand.json")
    md_file = export_markdown(cand_run, tmp_path / "cand.md")
    assert md_file.exists()
    assert "unsupported" in md_file.read_text(encoding="utf-8")
    assert load_run_result(base_file).run_id == base_run.run_id

    # CLI compare exits 1 on regression
    exit_code = cli_main(["compare", str(base_file), str(cand_file), "--tolerance", "0.02"])
    assert exit_code == 1


def test_cli_metrics_and_run_exit_codes(tmp_path: Path) -> None:
    assert cli_main(["metrics"]) == 0

    ds = Path(__file__).resolve().parents[1] / "datasets" / "sample" / "rag_basics.jsonl"
    base_out = (
        Path(__file__).resolve().parents[1]
        / "datasets"
        / "sample"
        / "rag_basics_outputs_baseline.jsonl"
    )
    cand_out = Path(__file__).resolve().parents[1] / "datasets" / "sample" / "rag_basics_outputs.jsonl"

    base_json = tmp_path / "baseline.json"
    cand_json = tmp_path / "candidate.json"
    cand_md = tmp_path / "candidate.md"

    rc_base = cli_main(
        [
            "run",
            "--dataset",
            str(ds),
            "--outputs",
            str(base_out),
            "--metrics",
            "faithfulness,hallucination_rate,retrieval",
            "--out",
            str(base_json),
        ]
    )
    assert rc_base == 0

    rc_cand = cli_main(
        [
            "run",
            "--dataset",
            str(ds),
            "--outputs",
            str(cand_out),
            "--metrics",
            "faithfulness,hallucination_rate,retrieval",
            "--out",
            str(cand_json),
            "--md",
            str(cand_md),
        ]
    )
    assert rc_cand == 1
    report_data = json.loads(cand_json.read_text(encoding="utf-8"))
    assert len(report_data["cases"]) == 8

    # Compare baseline vs candidate -> exits 1
    assert cli_main(["compare", str(base_json), str(cand_json)]) == 1
    # Compare baseline vs itself -> exits 0
    assert cli_main(["compare", str(base_json), str(base_json)]) == 0
