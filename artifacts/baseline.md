# EvalForge Run Report: `run_995bdc2f29d7`

- **Timestamp**: 2026-12-23T17:46:25.727894+00:00
- **Dataset**: `datasets/sample/rag_basics.jsonl` (version `4a267bd7a76f6d05`)
- **Target**: `imported`
- **Judge**: `mock:mock-deterministic-v1` (prompt `v1`)
- **Config Hash**: `7885aca6502eeb54`
- **Overall Score**: 0.9841
- **Case Pass Rate**: 87.5% (7/8)

## Metric Summary

| Metric | Version | Mean | Min | Max | Pass Rate | Evaluated | Skipped | Errored |
| --- | --- | --- | --- | --- | --- | --- | --- | --- |
| `faithfulness` | `1.0.0` | 1.0000 | 1.0000 | 1.0000 | 100.0% | 8 | 0 | 0 |
| `hallucination_rate` | `1.0.0` | 0.0000 | 0.0000 | 0.0000 | 100.0% | 8 | 0 | 0 |
| `retrieval` | `1.0.0` | 1.0000 | 1.0000 | 1.0000 | 100.0% | 8 | 0 | 0 |
| `answer_correctness` | `1.0.0` | 1.0000 | 1.0000 | 1.0000 | 100.0% | 8 | 0 | 0 |
| `answer_relevancy` | `1.0.0` | 0.8725 | 0.6000 | 1.0000 | 87.5% | 8 | 0 | 0 |
| `context_precision` | `1.0.0` | 1.0000 | 1.0000 | 1.0000 | 100.0% | 8 | 0 | 0 |
| `context_recall` | `1.0.0` | 1.0000 | 1.0000 | 1.0000 | 100.0% | 8 | 0 | 0 |
| `performance` | `1.0.0` | 1.0000 | 1.0000 | 1.0000 | 100.0% | 8 | 0 | 0 |

## Failure Groups

### `wrong_answer` (1 case(s))
- **Case IDs**: `rag-07`
- **Suggested Improvement**: Review prompt template, few-shot examples, and retrieval coverage against reference.

## Failed Cases & Evidence

### Case `rag-07`
- **Question**: Can RAG eliminate the need for fine-tuning for fresh facts?
- **Answer**: RAG injects up-to-date external knowledge at query time without retraining model weights.
- **Failure Types**: `wrong_answer`
- **Metric `answer_relevancy`** (score=0.6000, threshold=0.70): Answer relevancy=0.60 (threshold>=0.70).
  - `relevant`: RAG injects up-to-date external knowledge at query time without retraining model weights — Addresses question terms (question overlap=0.17)
