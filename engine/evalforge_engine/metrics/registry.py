"""Metric registry for discovering and instantiating registered metrics."""

from __future__ import annotations

from evalforge_engine.metrics.base import BaseMetric


class MetricRegistry:
    """Registry mapping metric names to BaseMetric subclasses."""

    def __init__(self) -> None:
        self._metrics: dict[str, type[BaseMetric]] = {}

    def register(self, metric_cls: type[BaseMetric]) -> type[BaseMetric]:
        if not metric_cls.name:
            raise ValueError(f"Metric class {metric_cls.__name__} must define a non-empty 'name'")
        self._metrics[metric_cls.name] = metric_cls
        return metric_cls

    def get(self, name: str) -> BaseMetric:
        if name not in self._metrics:
            available = ", ".join(sorted(self._metrics.keys()))
            raise KeyError(f"Unknown metric '{name}'. Available metrics: {available}")
        return self._metrics[name]()

    def list_metrics(self) -> list[BaseMetric]:
        return [self._metrics[name]() for name in sorted(self._metrics.keys())]

    def names(self) -> list[str]:
        return sorted(self._metrics.keys())


registry = MetricRegistry()


def register_metric(cls: type[BaseMetric]) -> type[BaseMetric]:
    """Decorator to register a BaseMetric subclass on the global registry."""
    return registry.register(cls)
