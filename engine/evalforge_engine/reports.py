"""JSON and Markdown report exporters."""

from __future__ import annotations

import json
from pathlib import Path

from evalforge_engine.compare import ComparisonResult
from evalforge_engine.contracts import RunResult


def export_json(run_result: RunResult, path: str | Path) -> Path:
    """Write full RunResult (including all evidence) to JSON."""
    out_path = Path(path)
    out_path.parent.mkdir(parents=True, exist_ok=True)
    with out_path.open("w", encoding="utf-8") as fh:
        json.dump(run_result.to_dict(), fh, indent=2, ensure_ascii=False)
    return out_path


def load_run_result(path: str | Path) -> RunResult:
    """Load a RunResult from a JSON report file."""
    in_path = Path(path)
    with in_path.open("r", encoding="utf-8") as fh:
        data = json.load(fh)
    return RunResult.from_dict(data)


def render_markdown(run_result: RunResult) -> str:
    """Render a RunResult as a human-readable Markdown report with evidence."""
    lines: list[str] = [
        f"# EvalForge Run Report: `{run_result.run_id}`",
        "",
        f"- **Timestamp**: {run_result.timestamp}",
        f"- **Dataset**: `{run_result.config.dataset_path}` (version `{run_result.config.dataset_version}`)",
        f"- **Target**: `{run_result.config.target_name}`",
        f"- **Judge**: `{run_result.config.judge_provider}:{run_result.config.judge_model}` (prompt `{run_result.config.judge_prompt_version}`)",
        f"- **Config Hash**: `{run_result.config.config_hash}`",
        f"- **Overall Score**: {run_result.overall_score if run_result.overall_score is not None else 'N/A'}",
        f"- **Case Pass Rate**: {run_result.pass_rate:.1%} ({sum(1 for c in run_result.cases if c.overall_passed)}/{len(run_result.cases)})",
        "",
    ]

    if run_result.warnings:
        lines.append("## Warnings")
        for w in run_result.warnings:
            lines.append(f"- {w}")
        lines.append("")

    lines.extend(
        [
            "## Metric Summary",
            "",
            "| Metric | Version | Mean | Min | Max | Pass Rate | Evaluated | Skipped | Errored |",
            "| --- | --- | --- | --- | --- | --- | --- | --- | --- |",
        ]
    )
    for name, agg in run_result.aggregates.items():
        mean_s = f"{agg.mean:.4f}" if agg.mean is not None else "N/A"
        min_s = f"{agg.min:.4f}" if agg.min is not None else "N/A"
        max_s = f"{agg.max:.4f}" if agg.max is not None else "N/A"
        pr_s = f"{agg.pass_rate:.1%}" if agg.pass_rate is not None else "N/A"
        lines.append(
            f"| `{name}` | `{agg.version}` | {mean_s} | {min_s} | {max_s} | {pr_s} | "
            f"{agg.evaluated_count} | {agg.skipped_count} | {agg.errored_count} |"
        )
    lines.append("")

    if run_result.failures:
        lines.extend(["## Failure Groups", ""])
        for fg in run_result.failures:
            lines.append(f"### `{fg.failure_type}` ({fg.count} case(s))")
            lines.append(f"- **Case IDs**: {', '.join(f'`{cid}`' for cid in fg.case_ids)}")
            lines.append(f"- **Suggested Improvement**: {fg.suggested_improvement}")
            lines.append("")

    failed_cases = [c for c in run_result.cases if not c.overall_passed]
    if failed_cases:
        lines.extend(["## Failed Cases & Evidence", ""])
        for cr in failed_cases:
            lines.append(f"### Case `{cr.case_id}`")
            lines.append(f"- **Question**: {cr.case.question}")
            if cr.output.error:
                lines.append(f"- **Target Error**: `{cr.output.error}`")
            else:
                lines.append(f"- **Answer**: {cr.output.answer}")
            lines.append(f"- **Failure Types**: {', '.join(f'`{f}`' for f in cr.failure_types)}")
            for m_name, mr in cr.metrics.items():
                if mr.skipped or mr.passed:
                    continue
                score_s = f"{mr.score:.4f}" if mr.score is not None else "ERR"
                lines.append(
                    f"- **Metric `{m_name}`** (score={score_s}, threshold={mr.threshold:.2f}): {mr.explanation}"
                )
                for ev in mr.evidence:
                    src = f" [source: {ev.source}]" if ev.source else ""
                    lines.append(f"  - `{ev.verdict}`: {ev.claim} — {ev.detail}{src}")
            lines.append("")

    return "\n".join(lines)


def export_markdown(run_result: RunResult, path: str | Path) -> Path:
    """Write Markdown report to disk."""
    out_path = Path(path)
    out_path.parent.mkdir(parents=True, exist_ok=True)
    out_path.write_text(render_markdown(run_result), encoding="utf-8")
    return out_path


def render_comparison_summary(comp: ComparisonResult) -> str:
    """Render a concise CLI/text summary of a ComparisonResult."""
    status = "PASSED" if comp.passed else "FAILED (REGRESSION DETECTED)"
    lines = [
        f"Comparison: {comp.baseline_run_id} -> {comp.candidate_run_id} | Gate: {status} (tolerance={comp.tolerance:.3f})"
    ]
    for w in comp.warnings:
        lines.append(f"  WARNING: {w}")
    for name, md in comp.metric_deltas.items():
        b_s = f"{md.baseline_mean:.4f}" if md.baseline_mean is not None else "N/A"
        c_s = f"{md.candidate_mean:.4f}" if md.candidate_mean is not None else "N/A"
        d_s = f"{md.delta:+.4f}" if md.delta is not None else "N/A"
        flag = " [REGRESSED]" if md.regressed else ""
        lines.append(f"  - {name}: {b_s} -> {c_s} (delta={d_s}){flag}")
    if comp.dropped_metrics:
        lines.append(f"  Dropped metrics: {', '.join(comp.dropped_metrics)}")
    if comp.newly_failed_cases:
        lines.append("  Newly failed cases:")
        for nf in comp.newly_failed_cases:
            lines.append(
                f"    * {nf.case_id}: metrics={nf.newly_failed_metrics} types={nf.failure_types}"
            )
    return "\n".join(lines)
