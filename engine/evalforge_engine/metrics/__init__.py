"""Built-in metrics package; importing registers all standard metrics."""

from evalforge_engine.metrics.base import BaseMetric, DEFAULT_PRICING_TABLE, MetricContext
from evalforge_engine.metrics.context_metrics import ContextPrecisionMetric, ContextRecallMetric
from evalforge_engine.metrics.correctness import AnswerCorrectnessMetric, AnswerRelevancyMetric
from evalforge_engine.metrics.faithfulness import FaithfulnessMetric, HallucinationRateMetric
from evalforge_engine.metrics.performance import (
    CostMetric,
    LatencyMetric,
    PerformanceMetric,
    estimate_cost_usd,
)
from evalforge_engine.metrics.ragas_adapter import RagasFaithfulnessAdapter, is_ragas_available
from evalforge_engine.metrics.registry import MetricRegistry, register_metric, registry
from evalforge_engine.metrics.retrieval import RetrievalMetric, compute_retrieval_stats

__all__ = [
    "AnswerCorrectnessMetric",
    "AnswerRelevancyMetric",
    "BaseMetric",
    "ContextPrecisionMetric",
    "ContextRecallMetric",
    "DEFAULT_PRICING_TABLE",
    "FaithfulnessMetric",
    "HallucinationRateMetric",
    "MetricContext",
    "MetricRegistry",
    "PerformanceMetric",
    "RagasFaithfulnessAdapter",
    "RetrievalMetric",
    "compute_retrieval_stats",
    "estimate_cost_usd",
    "is_ragas_available",
    "register_metric",
    "registry",
]
