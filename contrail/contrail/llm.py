"""LLM access through a LiteLLM proxy (OpenAI-compatible) or Azure OpenAI.

Everything else calls `complete_json()` and `embed()`, so changing providers is a
settings change. `FakeLLM` gives deterministic offline answers for tests and demos.
"""

from __future__ import annotations

import hashlib
import json
import logging
import math
import re
from typing import Any, Callable, Protocol

from .settings import Settings, get_settings

log = logging.getLogger(__name__)


class LLMError(RuntimeError):
    pass


class LLMClient(Protocol):
    model: str

    def complete_json(self, system: str, user: str, *, task: str = "generic") -> dict[str, Any]: ...
    def embed(self, texts: list[str]) -> list[list[float]] | None: ...


def extract_json(text: str) -> dict[str, Any]:
    """Parse a JSON object from a reply, tolerating ```json fences or a sentence around it."""
    text = (text or "").strip()
    m = re.search(r"```(?:json)?\s*(\{.*\})\s*```", text, re.S)
    if m:
        text = m.group(1)
    try:
        out = json.loads(text)
    except json.JSONDecodeError:
        a, b = text.find("{"), text.rfind("}")
        if a == -1 or b <= a:
            raise
        out = json.loads(text[a : b + 1])
    if not isinstance(out, dict):
        raise ValueError("expected a JSON object")
    return out


class OpenAICompatLLM:
    def __init__(self, s: Settings):
        self.s = s
        self.model = s.chat_model
        self.embedding_model = s.embed_model
        self.client = self._client(s)

    @staticmethod
    def _client(s: Settings):
        import httpx
        from openai import AzureOpenAI, OpenAI

        http_client = httpx.Client(verify=s.ca_bundle or True, timeout=s.llm_timeout)
        if s.llm_provider == "litellm":
            if not s.litellm_base_url or not s.llm_model:
                raise LLMError("LITELLM_BASE_URL and LLM_MODEL are required for LLM_PROVIDER=litellm")
            return OpenAI(base_url=s.litellm_base_url, api_key=s.litellm_api_key or "unused", http_client=http_client)
        if s.llm_provider == "azure":
            if not (s.azure_endpoint and s.azure_deployment):
                raise LLMError("AZURE_OPENAI_ENDPOINT and AZURE_OPENAI_DEPLOYMENT are required for LLM_PROVIDER=azure")
            common = dict(azure_endpoint=s.azure_endpoint, api_version=s.azure_api_version, http_client=http_client)
            if s.azure_api_key:
                return AzureOpenAI(api_key=s.azure_api_key, **common)
            try:  # keyless: managed identity / workload identity / az login
                from azure.identity import DefaultAzureCredential, get_bearer_token_provider
            except ImportError as exc:  # pragma: no cover
                raise LLMError("Set AZURE_OPENAI_API_KEY or install the azure-identity extra") from exc
            tp = get_bearer_token_provider(DefaultAzureCredential(), "https://cognitiveservices.azure.com/.default")
            return AzureOpenAI(azure_ad_token_provider=tp, **common)
        raise LLMError(f"Unknown LLM_PROVIDER {s.llm_provider!r}")

    def complete_json(self, system: str, user: str, *, task: str = "generic") -> dict[str, Any]:
        user = user[: self.s.llm_max_input_chars]
        messages: list[dict[str, str]] = [{"role": "system", "content": system}, {"role": "user", "content": user}]
        last = ""
        for attempt in range(2):
            kw: dict[str, Any] = dict(model=self.model, messages=messages, temperature=self.s.llm_temperature)
            try:
                resp = self.client.chat.completions.create(response_format={"type": "json_object"}, **kw)
            except Exception as exc:
                # Some models / gateway routes reject response_format or temperature; retry plain.
                log.debug("chat call with response_format failed (%s); retrying without it", exc)
                kw.pop("temperature", None)
                resp = self.client.chat.completions.create(**kw)
            last = resp.choices[0].message.content or ""
            try:
                return extract_json(last)
            except (ValueError, json.JSONDecodeError):
                log.warning("non-JSON reply for %s (attempt %d)", task, attempt + 1)
                messages = messages + [
                    {"role": "assistant", "content": last},
                    {"role": "user", "content": "Reply again with only the JSON object, no other text."},
                ]
        raise LLMError(f"model did not return JSON for {task}: {last[:200]}")

    def embed(self, texts: list[str]) -> list[list[float]] | None:
        if not self.embedding_model or not texts:
            return None
        resp = self.client.embeddings.create(model=self.embedding_model, input=[t[:8000] for t in texts])
        return [d.embedding for d in resp.data]


class FakeLLM:
    """Offline stand-in. Give it responder(task, system, user) -> dict to script answers."""

    model = "fake"

    def __init__(self, responder: Callable[[str, str, str], dict[str, Any]] | None = None, embeddings: bool = True):
        self.responder = responder
        self.embeddings = embeddings
        self.calls: list[dict[str, str]] = []

    def complete_json(self, system: str, user: str, *, task: str = "generic") -> dict[str, Any]:
        self.calls.append({"task": task, "system": system, "user": user})
        if self.responder:
            out = self.responder(task, system, user)
            if out is not None:
                return out
        return json.loads(json.dumps(FAKE_DEFAULTS.get(task, {})))

    def embed(self, texts: list[str]) -> list[list[float]] | None:
        """Hashed bag-of-words vectors: crude, but similar texts land close together."""
        if not self.embeddings:
            return None
        out = []
        for t in texts:
            v = [0.0] * 64
            for w in re.findall(r"[a-z0-9]+", t.lower()):
                v[int(hashlib.md5(w.encode()).hexdigest(), 16) % 64] += 1.0
            n = math.sqrt(sum(x * x for x in v)) or 1.0
            out.append([x / n for x in v])
        return out


FAKE_DEFAULTS: dict[str, dict[str, Any]] = {
    "draft_card": {
        "name": "Untitled tool",
        "summary": "Offline demo draft: connect an LLM for real summaries.",
        "description": "This card was drafted by the offline fake model.",
        "problem_solved": "",
        "inputs": [],
        "outputs": [],
        "tags": {"discipline": ["software"], "type": "tool", "maturity": "experimental", "topics": []},
        "suggested_new_tags": [],
        "package_names": [],
        "confidence": "low",
        "questions_for_owner": ["What problem does this solve?"],
    },
    "release_notes": {
        "headline": "Offline demo summary",
        "whats_new": ["Connect an LLM (LiteLLM or Azure) to get real release summaries."],
        "breaking_changes": [],
        "fixes": [],
        "upgrade_notes": [],
        "units_or_frames_changed": False,
        "risk": "low",
        "risk_reason": "Generated offline.",
    },
    "suggest_tags": {"tags": {"discipline": [], "type": None, "maturity": None, "topics": []}, "suggested_new_tags": []},
    "digest_intro": {"intro": "Here's what's new in the areas you follow."},
    "ask": {"answer": "Offline demo: connect an LLM to get answers.", "entry_ids": []},
}


_client: LLMClient | None = None


def get_llm() -> LLMClient | None:
    """The configured client, or None when AI is switched off (LLM_PROVIDER=off)."""
    global _client
    if _client is None:
        s = get_settings()
        if not s.ai_enabled:
            return None
        _client = FakeLLM() if s.llm_provider == "fake" else OpenAICompatLLM(s)
    return _client


def set_llm(client: LLMClient | None) -> None:
    """Override the client (tests, or embedding Contrail in another app)."""
    global _client
    _client = client
