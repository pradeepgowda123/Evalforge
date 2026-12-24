# EvalForge Run Report: `run_8349f378f722`

- **Timestamp**: 2026-12-23T17:46:26.979023+00:00
- **Dataset**: `datasets/sample/rag_basics.jsonl` (version `4a267bd7a76f6d05`)
- **Target**: `imported`
- **Judge**: `mock:mock-deterministic-v1` (prompt `v1`)
- **Config Hash**: `7885aca6502eeb54`
- **Overall Score**: 0.9059
- **Case Pass Rate**: 50.0% (4/8)

## Metric Summary

| Metric | Version | Mean | Min | Max | Pass Rate | Evaluated | Skipped | Errored |
| --- | --- | --- | --- | --- | --- | --- | --- | --- |
| `faithfulness` | `1.0.0` | 0.8125 | 0.0000 | 1.0000 | 75.0% | 8 | 0 | 0 |
| `hallucination_rate` | `1.0.0` | 0.1875 | 0.0000 | 1.0000 | 75.0% | 8 | 0 | 0 |
| `retrieval` | `1.0.0` | 0.8750 | 0.0000 | 1.0000 | 87.5% | 8 | 0 | 0 |
| `answer_correctness` | `1.0.0` | 0.8750 | 0.0000 | 1.0000 | 87.5% | 8 | 0 | 0 |
| `answer_relevancy` | `1.0.0` | 0.8725 | 0.6000 | 1.0000 | 87.5% | 8 | 0 | 0 |
| `context_precision` | `1.0.0` | 1.0000 | 1.0000 | 1.0000 | 100.0% | 8 | 0 | 0 |
| `context_recall` | `1.0.0` | 1.0000 | 1.0000 | 1.0000 | 100.0% | 8 | 0 | 0 |
| `performance` | `1.0.0` | 1.0000 | 1.0000 | 1.0000 | 100.0% | 8 | 0 | 0 |

## Failure Groups

### `contradiction` (1 case(s))
- **Case IDs**: `rag-05`
- **Suggested Improvement**: Tighten system prompt grounding instructions and verify context chunks do not conflict.

### `missing_source` (1 case(s))
- **Case IDs**: `rag-02`
- **Suggested Improvement**: Improve retriever recall (chunking, top_k, hybrid search, or query rewriting).

### `unsupported_claim` (1 case(s))
- **Case IDs**: `rag-01`
- **Suggested Improvement**: Instruct the model to abstain or cite only retrieved context; reduce temperature.

### `wrong_answer` (2 case(s))
- **Case IDs**: `rag-05`, `rag-07`
- **Suggested Improvement**: Review prompt template, few-shot examples, and retrieval coverage against reference.

## Failed Cases & Evidence

### Case `rag-01`
- **Question**: What is RAG?
- **Answer**: RAG combines retrieval and generation. It always guarantees correct answers.
- **Failure Types**: `unsupported_claim`
- **Metric `faithfulness`** (score=0.5000, threshold=0.75): 1/2 claims supported, 1 unsupported, 0 contradicted (score=0.50, threshold>=0.75).
  - `supported`: RAG combines retrieval and generation — Supported by context (token overlap=0.75) [source: RAG combines information retrieval with text generation.]
  - `unsupported`: It always guarantees correct answers — Unsupported absolute/universal claim (['always', 'guarantees']); token overlap=0.00
- **Metric `hallucination_rate`** (score=0.5000, threshold=0.25): 1/2 claims hallucinated (rate=0.50, threshold<=0.25).
  - `supported`: RAG combines retrieval and generation — Supported by context (token overlap=0.75) [source: RAG combines information retrieval with text generation.]
  - `unsupported`: It always guarantees correct answers — Unsupported absolute/universal claim (['always', 'guarantees']); token overlap=0.00

### Case `rag-02`
- **Question**: Why use chunking in RAG pipelines?
- **Answer**: Chunking splits large documents into smaller passages so embeddings capture focused semantics.
- **Failure Types**: `missing_source`
- **Metric `retrieval`** (score=0.0000, threshold=0.80): recall@k=0.00, precision@k=0.00, hit@k=0.00, MRR=0.00.
  - `miss`: expected_source:doc-chunking — Expected source missing from retrieved_sources [source: doc-chunking]

### Case `rag-05`
- **Question**: When was the Transformer architecture introduced?
- **Answer**: The Transformer architecture was introduced in 2020 in Attention Is All You Need.
- **Failure Types**: `contradiction`, `wrong_answer`
- **Metric `faithfulness`** (score=0.0000, threshold=0.75): 0/1 claims supported, 0 unsupported, 1 contradicted (score=0.00, threshold>=0.75).
  - `contradicted`: The Transformer architecture was introduced in 2020 in Attention Is All You Need — Numeric mismatch (['2020'] vs ['2017']) [source: The Transformer architecture was introduced in 2017 in the paper Attention Is All You Need.]
- **Metric `hallucination_rate`** (score=1.0000, threshold=0.25): 1/1 claims hallucinated (rate=1.00, threshold<=0.25).
  - `contradicted`: The Transformer architecture was introduced in 2020 in Attention Is All You Need — Numeric mismatch (['2020'] vs ['2017']) [source: The Transformer architecture was introduced in 2017 in the paper Attention Is All You Need.]
- **Metric `answer_correctness`** (score=0.0000, threshold=0.70): Correctness=0.00 (matched=0, wrong=2, missing=0, threshold>=0.70).
  - `wrong`: The Transformer architecture was introduced in 2017 — Contradicted by answer: Numeric mismatch (['2020'] vs ['2017']) [source: The Transformer architecture was introduced in 2017.]
  - `wrong`: The Transformer architecture was introduced in 2020 in Attention Is All You Need — Incorrect statement vs reference: Numeric mismatch (['2020'] vs ['2017']) [source: The Transformer architecture was introduced in 2017.]

### Case `rag-07`
- **Question**: Can RAG eliminate the need for fine-tuning for fresh facts?
- **Answer**: RAG injects up-to-date external knowledge at query time without retraining model weights.
- **Failure Types**: `wrong_answer`
- **Metric `answer_relevancy`** (score=0.6000, threshold=0.70): Answer relevancy=0.60 (threshold>=0.70).
  - `relevant`: RAG injects up-to-date external knowledge at query time without retraining model weights — Addresses question terms (question overlap=0.17)
