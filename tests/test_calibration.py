"""Calibration test measuring MockJudge agreement against human-labelled verdicts."""

from __future__ import annotations

import json
from pathlib import Path

from evalforge_engine.contracts import EvalCase, TargetOutput
from evalforge_engine.judge import MockJudge
from evalforge_engine.metrics import MetricContext, registry


def test_mock_judge_calibration_agreement() -> None:
    cal_path = Path(__file__).resolve().parents[1] / "datasets" / "calibration" / "calibration_v1.jsonl"
    rows = [
        json.loads(line)
        for line in cal_path.read_text(encoding="utf-8").splitlines()
        if line.strip()
    ]
    assert len(rows) >= 10

    judge = MockJudge()
    metric = registry.get("faithfulness")
    pass_agreements = 0
    claim_agreements = 0
    total_claims = 0

    for row in rows:
        case = EvalCase(id=row["id"], question=row["question"], context=row["context"])
        out = TargetOutput(case_id=row["id"], answer=row["answer"], retrieved_context=row["context"])
        res = metric.evaluate(case, out, MetricContext(judge=judge))

        if res.passed == bool(row["expected_faithfulness_passed"]):
            pass_agreements += 1

        predicted_verdicts = [ev.verdict for ev in res.evidence]
        expected_verdicts = list(row["expected_claim_verdicts"])
        for pred, exp in zip(predicted_verdicts, expected_verdicts):
            total_claims += 1
            if pred == exp:
                claim_agreements += 1

    pass_agreement_rate = pass_agreements / len(rows)
    claim_agreement_rate = claim_agreements / max(1, total_claims)
    print(
        f"\nCalibration ({len(rows)} cases, {total_claims} claims): "
        f"pass/fail agreement={pass_agreement_rate:.1%}, claim verdict agreement={claim_agreement_rate:.1%}"
    )
    assert pass_agreement_rate >= 0.9
    assert claim_agreement_rate >= 0.85
