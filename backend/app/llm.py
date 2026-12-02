"""LLM provider abstraction.

Supported generators:
* ``openai``  – any OpenAI-compatible Chat Completions API (OpenAI, Groq,
                OpenRouter, LM Studio, vLLM ...) via OPENAI_BASE_URL.
* ``azure``   – Azure OpenAI deployment.
* ``ollama``  – local open-weight models through the Ollama REST API.
* ``extractive`` – no LLM. Answers are built from the highest-scoring
                retrieved sentences and are labelled as extractive in the UI.

``LLM_PROVIDER=auto`` picks the first configured option in the order
azure -> openai -> ollama (if reachable) -> extractive.
"""

from __future__ import annotations

import logging
from dataclasses import dataclass

import httpx

from .config import Settings

log = logging.getLogger("bankassist.llm")


class LLMError(RuntimeError):
    pass


@dataclass
class ChatMessage:
    role: str
    content: str


class LLMProvider:
    name: str = "base"
    model: str = ""

    def generate(self, messages: list[ChatMessage]) -> str:  # pragma: no cover - interface
        raise NotImplementedError


class OpenAICompatibleProvider(LLMProvider):
    name = "openai"

    def __init__(self, base_url: str, api_key: str, model: str, timeout: float, temperature: float):
        self.base_url = base_url.rstrip("/")
        self.model = model
        self._headers = {"Authorization": f"Bearer {api_key}"}
        self._timeout = timeout
        self._temperature = temperature

    def _url(self) -> str:
        return f"{self.base_url}/chat/completions"

    def _payload(self, messages: list[ChatMessage]) -> dict:
        return {
            "model": self.model,
            "temperature": self._temperature,
            "messages": [{"role": m.role, "content": m.content} for m in messages],
        }

    def generate(self, messages: list[ChatMessage]) -> str:
        try:
            r = httpx.post(self._url(), headers=self._headers, json=self._payload(messages), timeout=self._timeout)
        except httpx.HTTPError as exc:
            raise LLMError(f"{self.name} request failed: {exc.__class__.__name__}") from exc
        if r.status_code >= 400:
            # never log request headers: they contain the API key
            raise LLMError(f"{self.name} returned HTTP {r.status_code}: {r.text[:200]}")
        try:
            return r.json()["choices"][0]["message"]["content"] or ""
        except (KeyError, IndexError, ValueError) as exc:
            raise LLMError(f"Unexpected {self.name} response shape") from exc


class AzureOpenAIProvider(OpenAICompatibleProvider):
    name = "azure"

    def __init__(self, endpoint: str, api_key: str, deployment: str, api_version: str, timeout: float, temperature: float):
        super().__init__(endpoint, api_key, deployment, timeout, temperature)
        self._headers = {"api-key": api_key}
        self._api_version = api_version

    def _url(self) -> str:
        return f"{self.base_url}/openai/deployments/{self.model}/chat/completions?api-version={self._api_version}"

    def _payload(self, messages: list[ChatMessage]) -> dict:
        p = super()._payload(messages)
        p.pop("model")
        return p


class OllamaProvider(LLMProvider):
    name = "ollama"

    def __init__(self, base_url: str, model: str, timeout: float, temperature: float):
        self.base_url = base_url.rstrip("/")
        self.model = model
        self._timeout = timeout
        self._temperature = temperature

    def is_available(self) -> bool:
        try:
            r = httpx.get(f"{self.base_url}/api/tags", timeout=1.5)
            if r.status_code != 200:
                return False
            names = {m.get("name", "") for m in r.json().get("models", [])}
            return self.model in names or f"{self.model}:latest" in names
        except httpx.HTTPError:
            return False

    def generate(self, messages: list[ChatMessage]) -> str:
        try:
            r = httpx.post(
                f"{self.base_url}/api/chat",
                json={
                    "model": self.model,
                    "stream": False,
                    "options": {"temperature": self._temperature},
                    "messages": [{"role": m.role, "content": m.content} for m in messages],
                },
                timeout=self._timeout,
            )
        except httpx.HTTPError as exc:
            raise LLMError(f"ollama request failed: {exc.__class__.__name__}") from exc
        if r.status_code >= 400:
            raise LLMError(f"ollama returned HTTP {r.status_code}: {r.text[:200]}")
        return r.json().get("message", {}).get("content", "")


def build_provider(s: Settings) -> LLMProvider | None:
    """Return a configured provider, or None for extractive mode."""
    choice = s.llm_provider
    if choice in ("azure", "auto") and s.azure_endpoint and s.azure_api_key and s.azure_deployment:
        return AzureOpenAIProvider(s.azure_endpoint, s.azure_api_key, s.azure_deployment, s.azure_api_version,
                                   s.llm_timeout_s, s.llm_temperature)
    if choice in ("openai", "auto") and s.openai_api_key:
        return OpenAICompatibleProvider(s.openai_base_url, s.openai_api_key, s.openai_model,
                                        s.llm_timeout_s, s.llm_temperature)
    if choice in ("ollama", "auto"):
        p = OllamaProvider(s.ollama_base_url, s.ollama_model, s.llm_timeout_s, s.llm_temperature)
        if choice == "ollama" or p.is_available():
            return p
    if choice not in ("auto", "extractive"):
        log.warning("LLM_PROVIDER=%s is not fully configured; falling back to extractive mode", choice)
    return None
