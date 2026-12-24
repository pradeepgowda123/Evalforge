"""Target adapters for imported outputs, built-in LLMs, and external HTTP apps."""

from __future__ import annotations

import json
import os
import time
import urllib.error
import urllib.request
from abc import ABC, abstractmethod
from typing import Any

from evalforge_engine.contracts import EvalCase, TargetOutput
from evalforge_engine.metrics.base import DEFAULT_PRICING_TABLE
from evalforge_engine.metrics.performance import estimate_cost_usd

DEFAULT_PROMPT_TEMPLATE = (
    "Answer the question using ONLY the provided context. "
    "If the context is insufficient, say so.\n\n"
    "Context:\n{context}\n\n"
    "Question: {question}"
)


class TargetAdapter(ABC):
    """Abstract target system adapter returning TargetOutput for an EvalCase."""

    name: str = "target"

    def config_snapshot(self) -> dict[str, Any]:
        return {"name": self.name}

    @abstractmethod
    def generate(self, case: EvalCase) -> TargetOutput:
        """Produce a TargetOutput for the given EvalCase (never raise on per-case failure)."""


class ImportedTargetAdapter(TargetAdapter):
    """Target adapter backed by pre-imported TargetOutputs keyed by case_id."""

    name = "imported"

    def __init__(self, outputs_by_id: dict[str, TargetOutput]) -> None:
        self.outputs_by_id = outputs_by_id

    def config_snapshot(self) -> dict[str, Any]:
        return {"name": self.name, "output_count": len(self.outputs_by_id)}

    def generate(self, case: EvalCase) -> TargetOutput:
        if case.id not in self.outputs_by_id:
            return TargetOutput(
                case_id=case.id,
                error=f"No imported output found for case_id '{case.id}'",
            )
        return self.outputs_by_id[case.id]


class LLMTargetAdapter(TargetAdapter):
    """Built-in LLM target adapter supporting OpenAI, Gemini, and Ollama via env keys."""

    def __init__(
        self,
        provider: str,
        model: str,
        prompt_template: str = DEFAULT_PROMPT_TEMPLATE,
        prompt_version: str = "v1",
        temperature: float = 0.0,
        max_tokens: int = 512,
        timeout_s: float = 30.0,
        pricing_table: dict[str, dict[str, float]] | None = None,
    ) -> None:
        self.provider = provider.strip().lower()
        self.model = model
        self.prompt_template = prompt_template
        self.prompt_version = prompt_version
        self.temperature = temperature
        self.max_tokens = max_tokens
        self.timeout_s = timeout_s
        self.pricing_table = pricing_table or dict(DEFAULT_PRICING_TABLE)
        self.name = f"llm:{self.provider}:{self.model}"

    def config_snapshot(self) -> dict[str, Any]:
        return {
            "name": self.name,
            "provider": self.provider,
            "model": self.model,
            "prompt_version": self.prompt_version,
            "temperature": self.temperature,
            "max_tokens": self.max_tokens,
        }

    def _render_prompt(self, case: EvalCase) -> str:
        ctx_block = "\n".join(f"- {c}" for c in case.context) if case.context else "(none)"
        return self.prompt_template.format(question=case.question, context=ctx_block)

    def generate(self, case: EvalCase) -> TargetOutput:
        t0 = time.perf_counter()
        prompt = self._render_prompt(case)
        try:
            answer, tokens = self._invoke_provider(prompt)
            latency_ms = round((time.perf_counter() - t0) * 1000.0, 2)
            cost_usd = estimate_cost_usd(tokens, self.model, self.pricing_table)
            return TargetOutput(
                case_id=case.id,
                answer=answer,
                retrieved_sources=list(case.expected_sources),
                retrieved_context=list(case.context),
                latency_ms=latency_ms,
                tokens=tokens,
                cost_usd=cost_usd,
            )
        except Exception as exc:
            latency_ms = round((time.perf_counter() - t0) * 1000.0, 2)
            return TargetOutput(
                case_id=case.id,
                latency_ms=latency_ms,
                error=f"{type(exc).__name__}: {exc}",
            )

    def _invoke_provider(self, prompt: str) -> tuple[str, int | None]:
        if self.provider == "openai":
            api_key = os.environ.get("OPENAI_API_KEY")
            if not api_key:
                raise RuntimeError("OPENAI_API_KEY environment variable is not set")
            base = (os.environ.get("OPENAI_BASE_URL") or "https://api.openai.com/v1").rstrip("/")
            data = _post_json(
                f"{base}/chat/completions",
                {
                    "model": self.model,
                    "temperature": self.temperature,
                    "max_tokens": self.max_tokens,
                    "messages": [{"role": "user", "content": prompt}],
                },
                {"Content-Type": "application/json", "Authorization": f"Bearer {api_key}"},
                self.timeout_s,
            )
            text = str(data["choices"][0]["message"]["content"])
            tokens = data.get("usage", {}).get("total_tokens")
            return text, int(tokens) if tokens is not None else None

        if self.provider == "gemini":
            api_key = os.environ.get("GEMINI_API_KEY") or os.environ.get("GOOGLE_API_KEY")
            if not api_key:
                raise RuntimeError("GEMINI_API_KEY (or GOOGLE_API_KEY) is not set")
            url = (
                f"https://generativelanguage.googleapis.com/v1beta/models/"
                f"{self.model}:generateContent?key={api_key}"
            )
            data = _post_json(
                url,
                {
                    "contents": [{"role": "user", "parts": [{"text": prompt}]}],
                    "generationConfig": {
                        "temperature": self.temperature,
                        "maxOutputTokens": self.max_tokens,
                    },
                },
                {"Content-Type": "application/json"},
                self.timeout_s,
            )
            text = str(data["candidates"][0]["content"]["parts"][0]["text"])
            tokens = data.get("usageMetadata", {}).get("totalTokenCount")
            return text, int(tokens) if tokens is not None else None

        if self.provider == "ollama":
            host = (os.environ.get("OLLAMA_HOST") or "http://localhost:11434").rstrip("/")
            data = _post_json(
                f"{host}/api/chat",
                {
                    "model": self.model,
                    "stream": False,
                    "options": {"temperature": self.temperature, "num_predict": self.max_tokens},
                    "messages": [{"role": "user", "content": prompt}],
                },
                {"Content-Type": "application/json"},
                self.timeout_s,
            )
            text = str(data["message"]["content"])
            eval_count = data.get("eval_count")
            prompt_count = data.get("prompt_eval_count")
            tokens = (
                int(eval_count) + int(prompt_count or 0) if eval_count is not None else None
            )
            return text, tokens

        raise ValueError(f"Unsupported LLM target provider '{self.provider}'")


def _extract_path(obj: Any, dotted_path: str) -> Any:
    parts = [p for p in dotted_path.replace("[].", ".").split(".") if p]
    cur: Any = obj
    for idx, part in enumerate(parts):
        if isinstance(cur, list):
            rest = ".".join(parts[idx:])
            extracted = []
            for item in cur:
                val = _extract_path(item, rest)
                if val is not None:
                    extracted.append(val)
            return extracted
        if isinstance(cur, dict) and part in cur:
            cur = cur[part]
        else:
            return None
    return cur


class HTTPTargetAdapter(TargetAdapter):
    """External HTTP app adapter with configurable headers, auth, request fields, and field mapping."""

    def __init__(
        self,
        url: str,
        headers: dict[str, str] | None = None,
        auth_bearer: str | None = None,
        field_mapping: dict[str, str] | None = None,
        static_payload: dict[str, Any] | None = None,
        timeout_s: float = 15.0,
    ) -> None:
        self.url = url
        self.headers = dict(headers or {})
        self.auth_bearer = auth_bearer
        self.static_payload = dict(static_payload or {})
        self.field_mapping = {
            "answer": "answer",
            "sources": "retrieved_sources",
            "context": "retrieved_context",
            "trace_id": "trace_id",
            "latency_ms": "latency_ms",
            "tokens": "tokens",
            "cost_usd": "cost_usd",
            **(field_mapping or {}),
        }
        self.timeout_s = timeout_s
        self.name = f"http:{url}"

    def config_snapshot(self) -> dict[str, Any]:
        # Never include auth secrets in config snapshots.
        return {
            "name": self.name,
            "url": self.url,
            "field_mapping": dict(self.field_mapping),
            "static_payload": dict(self.static_payload),
            "timeout_s": self.timeout_s,
        }

    def generate(self, case: EvalCase) -> TargetOutput:
        t0 = time.perf_counter()
        req_headers = {"Content-Type": "application/json", **self.headers}
        if self.auth_bearer:
            req_headers["Authorization"] = f"Bearer {self.auth_bearer}"
        payload: dict[str, Any] = {
            **self.static_payload,
            "case_id": case.id,
            "question": case.question,
            "context": case.context,
            "metadata": case.metadata,
        }
        try:
            data = _post_json(self.url, payload, req_headers, self.timeout_s)
            elapsed_ms = round((time.perf_counter() - t0) * 1000.0, 2)
            answer = str(_extract_path(data, self.field_mapping["answer"]) or "")
            raw_sources = _extract_path(data, self.field_mapping["sources"]) or []
            raw_context = _extract_path(data, self.field_mapping["context"]) or []
            trace_id = _extract_path(data, self.field_mapping["trace_id"])
            raw_latency = _extract_path(data, self.field_mapping["latency_ms"])
            raw_tokens = _extract_path(data, self.field_mapping["tokens"])
            raw_cost = _extract_path(data, self.field_mapping["cost_usd"])
            return TargetOutput(
                case_id=case.id,
                answer=answer,
                retrieved_sources=[str(s) for s in (raw_sources if isinstance(raw_sources, list) else [raw_sources])],
                retrieved_context=[str(c) for c in (raw_context if isinstance(raw_context, list) else [raw_context])],
                latency_ms=float(raw_latency) if raw_latency is not None else elapsed_ms,
                tokens=int(raw_tokens) if raw_tokens is not None else None,
                cost_usd=float(raw_cost) if raw_cost is not None else None,
                trace_id=str(trace_id) if trace_id is not None else None,
            )
        except Exception as exc:
            latency_ms = round((time.perf_counter() - t0) * 1000.0, 2)
            return TargetOutput(
                case_id=case.id,
                latency_ms=latency_ms,
                error=f"{type(exc).__name__}: {exc}",
            )


def _post_json(
    url: str,
    payload: dict[str, Any],
    headers: dict[str, str],
    timeout_s: float,
) -> dict[str, Any]:
    body = json.dumps(payload).encode("utf-8")
    req = urllib.request.Request(url, data=body, headers=headers, method="POST")
    try:
        with urllib.request.urlopen(req, timeout=timeout_s) as resp:
            return json.loads(resp.read().decode("utf-8"))
    except urllib.error.HTTPError as exc:
        err_text = exc.read().decode("utf-8", errors="replace")
        raise RuntimeError(f"HTTP {exc.code}: {err_text[:300]}") from exc
