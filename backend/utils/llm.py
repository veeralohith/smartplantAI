"""LLM abstraction layer.

Supports OpenAI, Google Gemini, Ollama (local) and a deterministic mock
provider. Selection happens through environment variables only:

    LLM_PROVIDER=mock|openai|gemini|ollama
    MODEL_NAME / GEMINI_MODEL / OLLAMA_MODEL
    OPENAI_API_KEY / GEMINI_API_KEY / OLLAMA_BASE_URL

The mock provider is a clearly-labeled, rule-based generator that reuses the
same prompt templates and *never* fabricates numbers: every figure in the
response is injected from the structured data the caller passes. It is the
default so the whole product works offline without API keys.
"""
from __future__ import annotations

import json
import re
import time
from typing import Any, Protocol

import httpx

from backend.config import settings

SYSTEM_PROMPT = (
    "You are WattWise Copilot, the AI energy assistant inside WattWise AI. "
    "Answer ONLY from the provided data/tool results. Never invent readings, "
    "savings, or anomalies. Distinguish observed facts from probable causes. "
    "Clearly label estimates and assumptions. Use the ₹ symbol for currency "
    "unless told otherwise. Be concise, specific and professional."
)


class LLMProvider(Protocol):
    name: str

    def complete(self, messages: list[dict], temperature: float = 0.2) -> str: ...


def _extract_json(text: str) -> dict[str, Any] | None:
    """Best-effort JSON extraction from an LLM reply."""
    try:
        return json.loads(text)
    except json.JSONDecodeError:
        pass
    m = re.search(r"\{.*\}", text, re.DOTALL)
    if m:
        try:
            return json.loads(m.group(0))
        except json.JSONDecodeError:
            return None
    return None


class OpenAIProvider:
    name = "openai"

    def __init__(self) -> None:
        self.api_key = settings.OPENAI_API_KEY
        self.model = settings.MODEL_NAME

    def complete(self, messages: list[dict], temperature: float = 0.2) -> str:
        url = "https://api.openai.com/v1/chat/completions"
        resp = httpx.post(
            url,
            headers={"Authorization": f"Bearer {self.api_key}"},
            json={
                "model": self.model,
                "messages": [{"role": "system", "content": SYSTEM_PROMPT}] + messages,
                "temperature": temperature,
            },
            timeout=settings.LLM_TIMEOUT_S,
        )
        resp.raise_for_status()
        return resp.json()["choices"][0]["message"]["content"]


class GeminiProvider:
    name = "gemini"

    def __init__(self) -> None:
        self.api_key = settings.GEMINI_API_KEY
        self.model = settings.GEMINI_MODEL

    def complete(self, messages: list[dict], temperature: float = 0.2) -> str:
        url = (
            f"https://generativelanguage.googleapis.com/v1beta/models/"
            f"{self.model}:generateContent?key={self.api_key}"
        )
        system = next((m["content"] for m in messages if m["role"] == "system"), SYSTEM_PROMPT)
        history = [m for m in messages if m["role"] != "system"]
        contents = []
        for m in history:
            contents.append({"role": "user" if m["role"] == "user" else "model",
                             "parts": [{"text": m["content"]}]})
        resp = httpx.post(
            url,
            json={
                "system_instruction": {"parts": [{"text": system}]},
                "contents": contents,
                "generationConfig": {"temperature": temperature},
            },
            timeout=settings.LLM_TIMEOUT_S,
        )
        resp.raise_for_status()
        return resp.json()["candidates"][0]["content"]["parts"][0]["text"]


class OllamaProvider:
    name = "ollama"

    def __init__(self) -> None:
        self.base = settings.OLLAMA_BASE_URL.rstrip("/")
        self.model = settings.OLLAMA_MODEL

    def complete(self, messages: list[dict], temperature: float = 0.2) -> str:
        resp = httpx.post(
            f"{self.base}/api/chat",
            json={"model": self.model, "messages": messages, "stream": False,
                  "options": {"temperature": temperature}},
            timeout=settings.LLM_TIMEOUT_S,
        )
        resp.raise_for_status()
        return resp.json()["message"]["content"]


class MockProvider:
    """Deterministic, data-grounded generator.

    It does not "understand" text: the caller passes a JSON `payload` of
    structured facts plus a `template`; the mock fills the template. Every
    number comes from the payload, so nothing is ever fabricated.
    """

    name = "mock"

    def complete(self, messages: list[dict], temperature: float = 0.2) -> str:
        # If the caller included a renderable template, fill it from payload.
        last = messages[-1]
        content = last.get("content", "")
        payload = last.get("payload", {})
        if isinstance(payload, dict) and payload.get("_template"):
            template = str(payload["_template"])
            try:
                return template.format(**{k: v for k, v in payload.items() if k != "_template"})
            except (KeyError, IndexError, ValueError):
                return template
        return "Simulated response: no template provided for this call. " \
               "(Configure LLM_PROVIDER=openai|gemini|ollama for generative answers.)"


class LLMClient:
    """Facade over providers with graceful fallback to mock."""

    def __init__(self) -> None:
        self.provider: LLMProvider = self._build()

    @property
    def name(self) -> str:
        return self.provider.name

    @property
    def is_mock(self) -> bool:
        return self.provider.name == "mock"

    def _build(self) -> LLMProvider:
        provider = settings.LLM_PROVIDER.strip().lower()
        if provider == "openai" and settings.OPENAI_API_KEY:
            return OpenAIProvider()
        if provider == "gemini" and settings.GEMINI_API_KEY:
            return GeminiProvider()
        if provider == "ollama":
            return OllamaProvider()
        return MockProvider()

    def complete(self, messages: list[dict], temperature: float = 0.2) -> str:
        try:
            return self.provider.complete(messages, temperature=temperature)
        except Exception as exc:  # noqa: BLE001 — fall back, never crash the app
            return (f"[{self.provider.name} unavailable ({exc.__class__.__name__})] "
                    f"Falling back to rule-based answer.\n"
                    f"{self._mock_fallback(messages)}")

    def _mock_fallback(self, messages: list[dict]) -> str:
        for m in reversed(messages):
            payload = m.get("payload")
            if isinstance(payload, dict) and payload.get("_template"):
                template = str(payload["_template"])
                try:
                    return template.format(**{k: v for k, v in payload.items() if k != "_template"})
                except (KeyError, ValueError):
                    return template
        return ""

    def structured(
        self,
        messages: list[dict],
        temperature: float = 0.1,
    ) -> dict[str, Any] | None:
        """Ask the model for a JSON object; returns parsed dict or None."""
        t0 = time.monotonic()
        text = self.complete(messages, temperature=temperature)
        data = _extract_json(text)
        if data is None:
            # Last resort for mock: payload itself is the JSON.
            payload = messages[-1].get("payload")
            if isinstance(payload, dict) and payload.get("_json"):
                return payload["_json"]
        return data


_client: LLMClient | None = None


def get_llm() -> LLMClient:
    global _client
    if _client is None:
        _client = LLMClient()
    return _client
