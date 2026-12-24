"""Judge abstraction with structured output, retries, MockJudge, and LLM adapters."""

from __future__ import annotations

import json
import os
import re
import time
import urllib.error
import urllib.request
from abc import ABC, abstractmethod
from dataclasses import dataclass, field
from typing import Any

_STOPWORDS = {
    "a", "an", "and", "are", "as", "at", "be", "by", "can", "do", "does",
    "for", "from", "has", "have", "how", "in", "is", "it", "its", "of", "on",
    "or", "that", "the", "their", "this", "to", "was", "were", "what", "when",
    "where", "which", "who", "why", "will", "with",
}

_NEGATIONS = {"not", "never", "no", "cannot", "cant", "neither", "nor", "without"}

_ABSOLUTE_MARKERS = {
    "always",
    "guarantees",
    "guarantee",
    "guaranteed",
    "100%",
    "every",
    "impossible",
    "eliminates",
    "infallible",
}

_ANTONYM_PAIRS = [
    ("always", "never"),
    ("always", "sometimes"),
    ("increases", "decreases"),
    ("increase", "decrease"),
    ("higher", "lower"),
    ("more", "less"),
    ("true", "false"),
    ("synchronous", "asynchronous"),
    ("open-source", "proprietary"),
    ("required", "optional"),
    ("enabled", "disabled"),
]


class JudgeExecutionError(RuntimeError):
    """Raised when a judge fails after retries or returns malformed output."""


@dataclass(slots=True)
class JudgeResponse:
    """Structured response returned by a Judge."""

    data: dict[str, Any]
    judge_model: str
    prompt_version: str
    raw_text: str = ""
    attempts: int = 1
    metadata: dict[str, Any] = field(default_factory=dict)


def _tokenize(text: str) -> list[str]:
    return re.findall(r"[a-z0-9][a-z0-9\-\.%]*", text.lower())


def _content_tokens(text: str) -> set[str]:
    return {t for t in _tokenize(text) if t not in _STOPWORDS and len(t) > 1}


def _extract_numbers(text: str) -> set[str]:
    return set(re.findall(r"\b\d+(?:\.\d+)?%?\b", text))


_SENTENCE_STARTERS = {
    "the", "a", "an", "it", "its", "this", "that", "these", "those",
    "in", "on", "at", "by", "for", "with", "when", "where", "what",
    "how", "why", "does", "do", "is", "are", "can", "could", "should",
    "would", "will", "may", "might", "must", "and", "but", "or", "if",
    "while", "although", "because", "since", "unless", "until",
    "you", "your", "yours", "we", "our", "ours", "they", "their", "theirs",
    "he", "she", "his", "her", "hers", "there", "here", "however",
    "therefore", "moreover", "furthermore", "additionally", "generally",
    "usually", "often", "sometimes", "always", "never", "all", "some",
    "many", "most", "few", "no", "none", "every", "each", "both",
}


def _sentence_start_offsets(text: str) -> set[int]:
    """Return character offsets where a sentence begins."""
    starts = {0}
    for m in re.finditer(r"(?:[.!?]|\n)+\s*", text):
        starts.add(m.end())
    return starts


def _extract_entities(text: str, other_text: str = "") -> set[str]:
    """Extract proper nouns and technical entities, ignoring sentence-start common words."""
    entities: set[str] = set()
    sentence_starts = _sentence_start_offsets(text)
    combined_text = f"{text} {other_text}"

    # 1. Multi-word capitalized phrases (e.g. "Priya Nair", "Rahul Mehta")
    multi_spans: list[tuple[int, int]] = []
    for m in re.finditer(r"\b([A-Z][a-zA-Z0-9\.\-]*(?:\s+[A-Z][a-zA-Z0-9\.\-]*)+)\b", text):
        phrase = m.group(1)
        words = phrase.split()
        # Trim leading sentence-starter if the phrase starts at sentence start (e.g. "The Transformer")
        if m.start() in sentence_starts and words[0].lower() in _SENTENCE_STARTERS:
            trimmed = " ".join(words[1:])
            if len(words[1:]) >= 2:
                entities.add(trimmed)
                multi_spans.append((m.start() + len(words[0]) + 1, m.end()))
            continue
        entities.add(phrase)
        multi_spans.append((m.start(), m.end()))

    # 2. Single capitalized tokens not already covered by a multi-word entity
    for m in re.finditer(r"\b([A-Z][a-zA-Z0-9\.\-]*)\b", text):
        if any(s <= m.start() and m.end() <= e for s, e in multi_spans):
            continue
        tok = m.group(1)
        tok_low = tok.lower()
        if tok_low in _SENTENCE_STARTERS or tok_low in _STOPWORDS:
            continue

        is_acronym_or_mixed = (
            tok.isupper()
            or any(c.isupper() for c in tok[1:])
            or "." in tok
            or any(c.isdigit() for c in tok)
        )
        if is_acronym_or_mixed:
            entities.add(tok)
            continue

        # Single TitleCase word at sentence start: skip common/plural nouns unless clearly a name
        if m.start() in sentence_starts:
            # Appears in lowercase anywhere in claim or context -> common noun
            if re.search(rf"\b{re.escape(tok_low)}\b", combined_text):
                continue
            # Plural TitleCase word at sentence start (e.g. "Customers", "Refunds") -> common noun
            if len(tok) > 3 and tok.endswith("s") and not tok.endswith("ss"):
                continue

        entities.add(tok)
    return entities


def _split_claims(text: str) -> list[str]:
    """Split text into atomic claims, including comma/conjunction-joined predicate lists."""
    sentence_parts = re.split(r"(?<=[.!?])\s+|\s*;\s*|\n+", text.strip())
    claims: list[str] = []
    for part in sentence_parts:
        part = part.strip().rstrip(".")
        if not part:
            continue
        # Split on ", and/but/while " and " and/but/while " when both sides have >= 2 content tokens
        sub_parts = re.split(r",?\s+(?:and|but|while)\s+", part)
        expanded: list[str] = []
        buf = sub_parts[0]
        for nxt in sub_parts[1:]:
            if len(_content_tokens(buf)) >= 2 and len(_content_tokens(nxt)) >= 2:
                expanded.append(buf.strip())
                buf = nxt
            else:
                buf = f"{buf} and {nxt}"
        expanded.append(buf.strip())

        # Further split comma-separated predicate clauses (e.g. "A improves X, adds Y")
        for seg in expanded:
            comma_parts = [c.strip() for c in seg.split(",")]
            if len(comma_parts) == 1:
                claims.append(seg)
                continue
            cbuf = comma_parts[0]
            for cnxt in comma_parts[1:]:
                if len(_content_tokens(cbuf)) >= 2 and len(_content_tokens(cnxt)) >= 2:
                    claims.append(cbuf.strip())
                    cbuf = cnxt
                else:
                    cbuf = f"{cbuf}, {cnxt}"
            claims.append(cbuf.strip())

    return [c for c in claims if c]


def _has_contradiction(claim: str, context: str) -> tuple[bool, str]:
    c_tokens = set(_tokenize(claim))
    x_tokens = set(_tokenize(context))
    shared_content = _content_tokens(claim) & _content_tokens(context)
    if len(shared_content) < 1:
        return False, ""

    # Negation polarity check when sharing substantial content
    c_neg = bool(c_tokens & _NEGATIONS)
    x_neg = bool(x_tokens & _NEGATIONS)
    if c_neg != x_neg and len(shared_content) >= 2:
        return True, "Negation polarity conflicts with context"

    # Antonym pair check
    for a, b in _ANTONYM_PAIRS:
        if (a in c_tokens and b in x_tokens) or (b in c_tokens and a in x_tokens):
            return True, f"Conflicting terms ('{a}' vs '{b}')"

    # Numeric mismatch check when sharing >= 2 content tokens
    c_nums = _extract_numbers(claim)
    x_nums = _extract_numbers(context)
    if c_nums and x_nums and c_nums != x_nums and len(shared_content) >= 2:
        return True, f"Numeric mismatch ({sorted(c_nums)} vs {sorted(x_nums)})"

    # Entity swap check: shared subject/context, but claim swaps a proper noun/entity
    c_ents = _extract_entities(claim, context)
    x_ents = _extract_entities(context, claim)
    c_only = c_ents - x_ents
    x_only = x_ents - c_ents
    if c_only and x_only and (len(shared_content) >= 2 or (c_ents & x_ents)):
        return True, f"Entity mismatch ({sorted(c_only)} vs {sorted(x_only)})"

    return False, ""


class Judge(ABC):
    """Abstract Judge interface with timeout, retry, and structured output."""

    def __init__(
        self,
        model: str,
        prompt_version: str = "v1",
        timeout_s: float = 30.0,
        max_retries: int = 2,
        backoff_base_s: float = 0.5,
    ) -> None:
        self.model = model
        self.prompt_version = prompt_version
        self.timeout_s = timeout_s
        self.max_retries = max_retries
        self.backoff_base_s = backoff_base_s

    @property
    @abstractmethod
    def provider_name(self) -> str:
        """Return the provider identifier (e.g., 'mock', 'openai', 'gemini', 'ollama')."""

    @abstractmethod
    def _call_model(self, system_prompt: str, user_prompt: str) -> str:
        """Execute one raw model call and return raw JSON text."""

    def evaluate_structured(
        self,
        task: str,
        payload: dict[str, Any],
        system_prompt: str,
        user_prompt: str,
        required_keys: tuple[str, ...] = (),
    ) -> JudgeResponse:
        """Call the judge with retry + backoff and validate JSON structure."""
        last_err: Exception | None = None
        for attempt in range(1, self.max_retries + 2):
            try:
                raw_text = self._call_model(system_prompt, user_prompt)
                parsed = self._parse_json_response(raw_text)
                for key in required_keys:
                    if key not in parsed:
                        raise ValueError(f"Judge JSON missing required key '{key}'")
                return JudgeResponse(
                    data=parsed,
                    judge_model=self.model,
                    prompt_version=self.prompt_version,
                    raw_text=raw_text,
                    attempts=attempt,
                )
            except Exception as exc:
                last_err = exc
                if attempt <= self.max_retries:
                    time.sleep(self.backoff_base_s * (2 ** (attempt - 1)))
                    continue
                break
        raise JudgeExecutionError(
            f"Judge '{self.provider_name}:{self.model}' failed on task '{task}' "
            f"after {self.max_retries + 1} attempts: {last_err}"
        ) from last_err

    @staticmethod
    def _parse_json_response(raw_text: str) -> dict[str, Any]:
        cleaned = raw_text.strip()
        if cleaned.startswith("```"):
            cleaned = re.sub(r"^```(?:json)?\s*", "", cleaned)
            cleaned = re.sub(r"\s*```$", "", cleaned)
        obj = json.loads(cleaned)
        if not isinstance(obj, dict):
            raise ValueError("Judge response must be a JSON object")
        return obj


class MockJudge(Judge):
    """Deterministic, rule-based, zero-cost Judge for tests, calibration, and demos."""

    def __init__(self, model: str = "mock-deterministic-v1", prompt_version: str = "v1") -> None:
        super().__init__(
            model=model,
            prompt_version=prompt_version,
            timeout_s=5.0,
            max_retries=0,
            backoff_base_s=0.0,
        )

    @property
    def provider_name(self) -> str:
        return "mock"

    def _call_model(self, system_prompt: str, user_prompt: str) -> str:
        # MockJudge overrides evaluate_structured directly using structured payload.
        return "{}"

    def evaluate_structured(
        self,
        task: str,
        payload: dict[str, Any],
        system_prompt: str,
        user_prompt: str,
        required_keys: tuple[str, ...] = (),
    ) -> JudgeResponse:
        if task == "faithfulness_claims":
            data = self._eval_faithfulness(payload)
        elif task == "answer_correctness":
            data = self._eval_correctness(payload)
        elif task == "answer_relevancy":
            data = self._eval_relevancy(payload)
        elif task == "context_precision":
            data = self._eval_context_precision(payload)
        elif task == "context_recall":
            data = self._eval_context_recall(payload)
        else:
            raise JudgeExecutionError(f"MockJudge does not support task '{task}'")

        return JudgeResponse(
            data=data,
            judge_model=self.model,
            prompt_version=self.prompt_version,
            raw_text=json.dumps(data),
            attempts=1,
        )

    @staticmethod
    def _eval_faithfulness(payload: dict[str, Any]) -> dict[str, Any]:
        answer = str(payload.get("answer", ""))
        contexts: list[str] = [str(c) for c in (payload.get("contexts") or [])]
        claims = _split_claims(answer)
        if not claims:
            return {"claims": []}

        results: list[dict[str, Any]] = []
        for claim in claims:
            claim_tokens = _content_tokens(claim)
            raw_claim_tokens = set(_tokenize(claim))
            best_ctx: str | None = None
            best_overlap = 0.0
            contradiction_found = False
            contradiction_reason = ""
            contradiction_ctx: str | None = None

            for ctx in contexts:
                is_contra, reason = _has_contradiction(claim, ctx)
                if is_contra:
                    contradiction_found = True
                    contradiction_reason = reason
                    contradiction_ctx = ctx
                    break

                ctx_tokens = _content_tokens(ctx)
                if not claim_tokens:
                    overlap = 0.0
                else:
                    overlap = len(claim_tokens & ctx_tokens) / len(claim_tokens)
                if overlap > best_overlap:
                    best_overlap = overlap
                    best_ctx = ctx

            if contradiction_found:
                results.append(
                    {
                        "claim": claim,
                        "verdict": "contradicted",
                        "source": contradiction_ctx,
                        "detail": contradiction_reason,
                    }
                )
                continue

            # Check for absolute/universal claims not explicitly present in best matching context
            abs_in_claim = raw_claim_tokens & _ABSOLUTE_MARKERS
            abs_in_ctx = set(_tokenize(best_ctx or "")) & _ABSOLUTE_MARKERS
            novel_absolutes = abs_in_claim - abs_in_ctx
            if novel_absolutes:
                results.append(
                    {
                        "claim": claim,
                        "verdict": "unsupported",
                        "source": best_ctx if best_overlap > 0.1 else None,
                        "detail": (
                            f"Unsupported absolute/universal claim ({sorted(novel_absolutes)}); "
                            f"token overlap={best_overlap:.2f}"
                        ),
                    }
                )
                continue

            # Require proper-noun entities in claim to appear in best matching context
            claim_ents = _extract_entities(claim, best_ctx or "")
            missing_ents = {e for e in claim_ents if e.lower() not in (best_ctx or "").lower()}
            if missing_ents and best_ctx is not None:
                results.append(
                    {
                        "claim": claim,
                        "verdict": "unsupported",
                        "source": best_ctx if best_overlap > 0.1 else None,
                        "detail": f"Unverified entities not in context ({sorted(missing_ents)})",
                    }
                )
                continue

            min_overlap = 0.60 if len(claim_tokens) >= 4 else 0.50
            if best_overlap >= min_overlap and best_ctx is not None:
                results.append(
                    {
                        "claim": claim,
                        "verdict": "supported",
                        "source": best_ctx,
                        "detail": f"Supported by context (token overlap={best_overlap:.2f})",
                    }
                )
            else:
                results.append(
                    {
                        "claim": claim,
                        "verdict": "unsupported",
                        "source": best_ctx if best_overlap > 0.1 else None,
                        "detail": f"Insufficient context support (max overlap={best_overlap:.2f})",
                    }
                )

        return {"claims": results}

    @staticmethod
    def _eval_correctness(payload: dict[str, Any]) -> dict[str, Any]:
        answer = str(payload.get("answer", ""))
        reference = str(payload.get("reference", ""))
        ref_points = _split_claims(reference)
        ans_claims = _split_claims(answer)

        matched: list[dict[str, Any]] = []
        missing: list[dict[str, Any]] = []
        wrong: list[dict[str, Any]] = []

        for pt in ref_points:
            pt_tokens = _content_tokens(pt)
            contra, reason = _has_contradiction(answer, pt)
            if contra:
                wrong.append({"point": pt, "detail": f"Contradicted by answer: {reason}"})
                continue
            ans_tokens = _content_tokens(answer)
            overlap = len(pt_tokens & ans_tokens) / max(1, len(pt_tokens))
            if overlap >= 0.4:
                matched.append({"point": pt, "detail": f"Matched (overlap={overlap:.2f})"})
            else:
                missing.append({"point": pt, "detail": f"Missing from answer (overlap={overlap:.2f})"})

        # Check if any answer claim introduces a contradiction against reference
        for ac in ans_claims:
            contra, reason = _has_contradiction(ac, reference)
            if contra and not any(w["point"] == ac for w in wrong):
                wrong.append({"point": ac, "detail": f"Incorrect statement vs reference: {reason}"})

        total = max(1, len(matched) + len(missing) + len(wrong))
        score = max(0.0, (len(matched) - 0.5 * len(wrong)) / total)
        return {
            "score": round(score, 4),
            "matched_points": matched,
            "wrong_points": wrong,
            "missing_points": missing,
        }

    @staticmethod
    def _eval_relevancy(payload: dict[str, Any]) -> dict[str, Any]:
        question = str(payload.get("question", ""))
        answer = str(payload.get("answer", ""))
        q_tokens = _content_tokens(question)
        a_tokens = _content_tokens(answer)
        if not answer.strip():
            return {
                "score": 0.0,
                "items": [{"claim": "<empty>", "verdict": "irrelevant", "detail": "Empty answer"}],
            }

        overlap = len(q_tokens & a_tokens) / max(1, len(q_tokens))
        claims = _split_claims(answer)
        items: list[dict[str, Any]] = []
        relevant_claims = 0
        for claim in claims:
            c_tokens = _content_tokens(claim)
            c_ov = len(c_tokens & q_tokens) / max(1, len(q_tokens))
            if c_ov > 0 or len(c_tokens & a_tokens) >= 2 and overlap >= 0.3:
                relevant_claims += 1
                items.append(
                    {
                        "claim": claim,
                        "verdict": "relevant",
                        "detail": f"Addresses question terms (question overlap={c_ov:.2f})",
                    }
                )
            else:
                items.append(
                    {
                        "claim": claim,
                        "verdict": "irrelevant",
                        "detail": "Does not directly address question terms",
                    }
                )
        claim_ratio = relevant_claims / max(1, len(claims))
        score = round(min(1.0, 0.6 * min(1.0, overlap / 0.5) + 0.4 * claim_ratio), 4)
        return {"score": score, "items": items}

    @staticmethod
    def _eval_context_precision(payload: dict[str, Any]) -> dict[str, Any]:
        question = str(payload.get("question", ""))
        reference = str(payload.get("reference") or "")
        contexts: list[str] = [str(c) for c in (payload.get("contexts") or [])]
        target_tokens = _content_tokens(question) | _content_tokens(reference)
        target_ents = _extract_entities(question) | _extract_entities(reference)

        items: list[dict[str, Any]] = []
        relevant = 0
        for idx, ctx in enumerate(contexts):
            ctx_tokens = _content_tokens(ctx)
            shared = ctx_tokens & target_tokens
            ratio = len(shared) / max(1, len(target_tokens))
            ctx_ents = _extract_entities(ctx)
            # If question specifies distinct entities not present in chunk, reject high-overlap false positives
            ent_mismatch = bool(target_ents and ctx_ents and not (target_ents & ctx_ents))
            if not ent_mismatch and (len(shared) >= 2 or ratio >= 0.2):
                relevant += 1
                items.append(
                    {
                        "claim": f"context[{idx}]",
                        "verdict": "relevant",
                        "source": ctx,
                        "detail": f"Relevant ({len(shared)} shared key terms)",
                    }
                )
            else:
                items.append(
                    {
                        "claim": f"context[{idx}]",
                        "verdict": "irrelevant",
                        "source": ctx,
                        "detail": f"Irrelevant ({len(shared)} shared key terms)",
                    }
                )
        score = round(relevant / max(1, len(contexts)), 4) if contexts else 0.0
        return {"score": score, "items": items}

    @staticmethod
    def _eval_context_recall(payload: dict[str, Any]) -> dict[str, Any]:
        reference = str(payload.get("reference", ""))
        contexts: list[str] = [str(c) for c in (payload.get("contexts") or [])]
        ref_points = _split_claims(reference)
        if not ref_points:
            return {"score": 1.0, "items": []}

        items: list[dict[str, Any]] = []
        covered = 0
        for pt in ref_points:
            pt_tokens = _content_tokens(pt)
            best_ov = 0.0
            best_ctx: str | None = None
            for ctx in contexts:
                ov = len(pt_tokens & _content_tokens(ctx)) / max(1, len(pt_tokens))
                if ov > best_ov:
                    best_ov = ov
                    best_ctx = ctx
            if best_ov >= 0.4 and best_ctx is not None:
                covered += 1
                items.append(
                    {
                        "claim": pt,
                        "verdict": "supported",
                        "source": best_ctx,
                        "detail": f"Covered by retrieved context (overlap={best_ov:.2f})",
                    }
                )
            else:
                items.append(
                    {
                        "claim": pt,
                        "verdict": "missing",
                        "source": best_ctx if best_ov > 0.1 else None,
                        "detail": f"Not covered by retrieved context (max overlap={best_ov:.2f})",
                    }
                )
        score = round(covered / len(ref_points), 4)
        return {"score": score, "items": items}


def _http_post_json(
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
        err_body = exc.read().decode("utf-8", errors="replace")
        raise RuntimeError(f"HTTP {exc.code}: {err_body[:300]}") from exc


class OpenAIJudge(Judge):
    """OpenAI chat-completions structured-JSON judge (key from OPENAI_API_KEY)."""

    def __init__(
        self,
        model: str = "gpt-4o-mini",
        prompt_version: str = "v1",
        timeout_s: float = 30.0,
        max_retries: int = 2,
        base_url: str | None = None,
    ) -> None:
        super().__init__(
            model=model,
            prompt_version=prompt_version,
            timeout_s=timeout_s,
            max_retries=max_retries,
        )
        self.base_url = (base_url or os.environ.get("OPENAI_BASE_URL") or "https://api.openai.com/v1").rstrip("/")

    @property
    def provider_name(self) -> str:
        return "openai"

    def _call_model(self, system_prompt: str, user_prompt: str) -> str:
        api_key = os.environ.get("OPENAI_API_KEY")
        if not api_key:
            raise JudgeExecutionError("OPENAI_API_KEY environment variable is not set")
        data = _http_post_json(
            url=f"{self.base_url}/chat/completions",
            payload={
                "model": self.model,
                "temperature": 0.0,
                "response_format": {"type": "json_object"},
                "messages": [
                    {"role": "system", "content": system_prompt},
                    {"role": "user", "content": user_prompt},
                ],
            },
            headers={
                "Content-Type": "application/json",
                "Authorization": f"Bearer {api_key}",
            },
            timeout_s=self.timeout_s,
        )
        return str(data["choices"][0]["message"]["content"])


class GeminiJudge(Judge):
    """Google Gemini structured-JSON judge (key from GEMINI_API_KEY or GOOGLE_API_KEY)."""

    def __init__(
        self,
        model: str = "gemini-2.0-flash",
        prompt_version: str = "v1",
        timeout_s: float = 30.0,
        max_retries: int = 2,
    ) -> None:
        super().__init__(
            model=model,
            prompt_version=prompt_version,
            timeout_s=timeout_s,
            max_retries=max_retries,
        )

    @property
    def provider_name(self) -> str:
        return "gemini"

    def _call_model(self, system_prompt: str, user_prompt: str) -> str:
        api_key = os.environ.get("GEMINI_API_KEY") or os.environ.get("GOOGLE_API_KEY")
        if not api_key:
            raise JudgeExecutionError("GEMINI_API_KEY (or GOOGLE_API_KEY) environment variable is not set")
        url = (
            f"https://generativelanguage.googleapis.com/v1beta/models/"
            f"{self.model}:generateContent?key={api_key}"
        )
        data = _http_post_json(
            url=url,
            payload={
                "systemInstruction": {"parts": [{"text": system_prompt}]},
                "contents": [{"role": "user", "parts": [{"text": user_prompt}]}],
                "generationConfig": {
                    "temperature": 0.0,
                    "responseMimeType": "application/json",
                },
            },
            headers={"Content-Type": "application/json"},
            timeout_s=self.timeout_s,
        )
        return str(data["candidates"][0]["content"]["parts"][0]["text"])


class OllamaJudge(Judge):
    """Local Ollama structured-JSON judge (host from OLLAMA_HOST)."""

    def __init__(
        self,
        model: str = "llama3.1",
        prompt_version: str = "v1",
        timeout_s: float = 60.0,
        max_retries: int = 2,
        host: str | None = None,
    ) -> None:
        super().__init__(
            model=model,
            prompt_version=prompt_version,
            timeout_s=timeout_s,
            max_retries=max_retries,
        )
        self.host = (host or os.environ.get("OLLAMA_HOST") or "http://localhost:11434").rstrip("/")

    @property
    def provider_name(self) -> str:
        return "ollama"

    def _call_model(self, system_prompt: str, user_prompt: str) -> str:
        data = _http_post_json(
            url=f"{self.host}/api/chat",
            payload={
                "model": self.model,
                "stream": False,
                "format": "json",
                "options": {"temperature": 0.0},
                "messages": [
                    {"role": "system", "content": system_prompt},
                    {"role": "user", "content": user_prompt},
                ],
            },
            headers={"Content-Type": "application/json"},
            timeout_s=self.timeout_s,
        )
        return str(data["message"]["content"])


def build_judge(
    provider: str = "mock",
    model: str | None = None,
    prompt_version: str = "v1",
    timeout_s: float = 30.0,
    max_retries: int = 2,
) -> Judge:
    """Factory to instantiate a Judge by provider name."""
    norm = provider.strip().lower()
    if norm == "mock":
        return MockJudge(model=model or "mock-deterministic-v1", prompt_version=prompt_version)
    if norm == "openai":
        return OpenAIJudge(
            model=model or "gpt-4o-mini",
            prompt_version=prompt_version,
            timeout_s=timeout_s,
            max_retries=max_retries,
        )
    if norm == "gemini":
        return GeminiJudge(
            model=model or "gemini-2.0-flash",
            prompt_version=prompt_version,
            timeout_s=timeout_s,
            max_retries=max_retries,
        )
    if norm == "ollama":
        return OllamaJudge(
            model=model or "llama3.1",
            prompt_version=prompt_version,
            timeout_s=timeout_s,
            max_retries=max_retries,
        )
    raise ValueError(f"Unknown judge provider '{provider}'. Expected mock, openai, gemini, or ollama.")
