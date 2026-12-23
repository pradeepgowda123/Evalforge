"""CI-ready command-line interface for EvalForge."""

from __future__ import annotations

import argparse
import json
import sys
from pathlib import Path
from typing import Sequence

from evalforge_engine.compare import ComparisonMismatchError, compare_runs
from evalforge_engine.io import load_dataset, load_target_outputs
from evalforge_engine.judge import build_judge
from evalforge_engine.metrics import registry
from evalforge_engine.reports import (
    export_json,
    export_markdown,
    load_run_result,
    render_comparison_summary,
)
from evalforge_engine.runner import EvalRunner
from evalforge_engine.targets import HTTPTargetAdapter, ImportedTargetAdapter, LLMTargetAdapter


def _parse_thresholds(items: list[str] | None) -> dict[str, float]:
    out: dict[str, float] = {}
    for item in items or []:
        if "=" not in item:
            raise ValueError(f"Invalid threshold '{item}'. Expected metric=value.")
        k, v = item.split("=", 1)
        out[k.strip()] = float(v.strip())
    return out


def _cmd_metrics() -> int:
    print("Registered EvalForge Metrics:")
    for m in registry.list_metrics():
        direction = ">=" if m.higher_is_better else "<="
        reqs = ", ".join(m.required_inputs) if m.required_inputs else "telemetry/optional"
        judge_tag = "judge" if m.requires_judge else "deterministic"
        print(
            f"  - {m.name} (v{m.version}) [{judge_tag}] "
            f"default {direction} {m.default_threshold} | requires: {reqs}"
        )
        print(f"      {m.description}")
    return 0


def _cmd_run(args: argparse.Namespace) -> int:
    ds_res = load_dataset(args.dataset)
    if ds_res.errors:
        print(f"Dataset validation errors ({len(ds_res.errors)}):", file=sys.stderr)
        for err in ds_res.errors:
            print(f"  Row {err.row_number}: {err.reason}", file=sys.stderr)

    if not ds_res.cases:
        print("Error: No valid test cases loaded.", file=sys.stderr)
        return 2

    warnings: list[str] = []
    if ds_res.errors:
        warnings.append(f"{len(ds_res.errors)} dataset row(s) failed validation and were excluded.")

    if args.outputs:
        out_res = load_target_outputs(args.outputs, ds_res.cases)
        if out_res.errors:
            print(f"Target output validation errors ({len(out_res.errors)}):", file=sys.stderr)
            for err in out_res.errors:
                print(f"  Row {err.row_number}: {err.reason}", file=sys.stderr)
            warnings.append(f"{len(out_res.errors)} output row(s) failed validation.")
        if out_res.unmatched_output_ids:
            msg = f"Unmatched output IDs (not in dataset): {', '.join(out_res.unmatched_output_ids)}"
            print(msg, file=sys.stderr)
            warnings.append(msg)
        if out_res.missing_case_ids:
            msg = f"Cases missing imported outputs: {', '.join(out_res.missing_case_ids)}"
            print(msg, file=sys.stderr)
            warnings.append(msg)
        target = ImportedTargetAdapter(out_res.outputs_by_id)
    elif args.target_url:
        headers = json.loads(args.target_headers) if args.target_headers else {}
        mapping = json.loads(args.field_mapping) if args.field_mapping else None
        target = HTTPTargetAdapter(
            url=args.target_url,
            headers=headers,
            field_mapping=mapping,
            timeout_s=args.timeout,
        )
    elif args.target_provider:
        target = LLMTargetAdapter(
            provider=args.target_provider,
            model=args.target_model or "gpt-4o-mini",
            temperature=args.temperature,
            max_tokens=args.max_tokens,
            timeout_s=args.timeout,
        )
    else:
        print("Error: Provide --outputs, --target-url, or --target-provider.", file=sys.stderr)
        return 2

    metric_names = [m.strip() for m in args.metrics.split(",") if m.strip()]
    thresholds = _parse_thresholds(args.threshold)
    judge = build_judge(
        provider=args.judge,
        model=args.judge_model,
        prompt_version=args.judge_prompt_version,
        timeout_s=args.timeout,
    )

    runner = EvalRunner(
        judge=judge,
        thresholds=thresholds,
        concurrency=args.concurrency,
        use_ragas=args.use_ragas,
        top_k=args.top_k,
    )
    run_result = runner.run(
        cases=ds_res.cases,
        target=target,
        metric_names=metric_names,
        dataset_path=str(args.dataset),
        dataset_version=ds_res.dataset_version,
        warnings=warnings,
    )

    if args.out:
        export_json(run_result, args.out)
    if args.md:
        export_markdown(run_result, args.md)

    print(
        f"Run {run_result.run_id} | Cases: {len(run_result.cases)} | "
        f"Overall Score: {run_result.overall_score} | Pass Rate: {run_result.pass_rate:.1%}"
    )
    for name, agg in run_result.aggregates.items():
        mean_s = f"{agg.mean:.4f}" if agg.mean is not None else "N/A"
        pr_s = f"{agg.pass_rate:.1%}" if agg.pass_rate is not None else "N/A"
        print(
            f"  {name} (v{agg.version}): mean={mean_s}, pass_rate={pr_s}, "
            f"evaluated={agg.evaluated_count}, skipped={agg.skipped_count}, errored={agg.errored_count}"
        )

    if run_result.failures:
        print("Failures by type:")
        for fg in run_result.failures:
            print(f"  - {fg.failure_type} ({fg.count}): {fg.case_ids} -> {fg.suggested_improvement}")

    return 0 if run_result.pass_rate == 1.0 else 1


def _cmd_compare(args: argparse.Namespace) -> int:
    baseline = load_run_result(args.baseline)
    candidate = load_run_result(args.candidate)
    try:
        comp = compare_runs(
            baseline=baseline,
            candidate=candidate,
            tolerance=args.tolerance,
            strict=args.strict,
        )
    except ComparisonMismatchError as exc:
        print(f"Comparison refused (--strict): {exc}", file=sys.stderr)
        return 2

    print(render_comparison_summary(comp))
    if args.out:
        out_path = Path(args.out)
        out_path.parent.mkdir(parents=True, exist_ok=True)
        out_path.write_text(json.dumps(comp.to_dict(), indent=2), encoding="utf-8")

    return 0 if comp.passed else 1


def build_parser() -> argparse.ArgumentParser:
    parser = argparse.ArgumentParser(prog="evalforge", description="EvalForge LLM & RAG Evaluation CLI")
    sub = parser.add_subparsers(dest="command", required=True)

    sub.add_parser("metrics", help="List all registered evaluation metrics")

    run_p = sub.add_parser("run", help="Run an evaluation suite")
    run_p.add_argument("--dataset", required=True, help="Path to CSV/JSON/JSONL test cases")
    run_p.add_argument("--outputs", help="Path to imported TargetOutputs (CSV/JSON/JSONL)")
    run_p.add_argument("--target-provider", choices=["openai", "gemini", "ollama"])
    run_p.add_argument("--target-model", help="Model name for built-in LLM target")
    run_p.add_argument("--target-url", help="External HTTP target endpoint URL")
    run_p.add_argument("--target-headers", help="JSON object of extra HTTP headers")
    run_p.add_argument("--field-mapping", help="JSON object mapping answer/sources/context/trace_id")
    run_p.add_argument("--temperature", type=float, default=0.0)
    run_p.add_argument("--max-tokens", type=int, default=512)
    run_p.add_argument(
        "--metrics",
        default="faithfulness,hallucination_rate,retrieval",
        help="Comma-separated metric names",
    )
    run_p.add_argument("--threshold", action="append", help="Override metric threshold (metric=val)")
    run_p.add_argument("--judge", default="mock", choices=["mock", "openai", "gemini", "ollama"])
    run_p.add_argument("--judge-model", help="Override judge model name")
    run_p.add_argument("--judge-prompt-version", default="v1")
    run_p.add_argument("--concurrency", type=int, default=1)
    run_p.add_argument("--top-k", type=int, default=None)
    run_p.add_argument("--timeout", type=float, default=30.0)
    run_p.add_argument("--use-ragas", action="store_true", help="Enable optional RAGAS cross-validation")
    run_p.add_argument("--out", help="Output JSON report path")
    run_p.add_argument("--md", help="Output Markdown report path")

    cmp_p = sub.add_parser("compare", help="Compare baseline and candidate JSON run reports")
    cmp_p.add_argument("baseline", help="Baseline RunResult JSON path")
    cmp_p.add_argument("candidate", help="Candidate RunResult JSON path")
    cmp_p.add_argument("--tolerance", type=float, default=0.02, help="Allowed metric drop tolerance")
    cmp_p.add_argument("--strict", action="store_true", help="Refuse comparison on dataset/config mismatch")
    cmp_p.add_argument("--out", help="Optional JSON output path for comparison result")

    return parser


def main(argv: Sequence[str] | None = None) -> int:
    parser = build_parser()
    args = parser.parse_args(argv)
    if args.command == "metrics":
        return _cmd_metrics()
    if args.command == "run":
        return _cmd_run(args)
    if args.command == "compare":
        return _cmd_compare(args)
    parser.print_help()
    return 2


if __name__ == "__main__":
    sys.exit(main())
