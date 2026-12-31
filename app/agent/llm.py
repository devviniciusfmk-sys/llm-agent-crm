"""Model providers. One call per answer: the job queue owns the retries."""

from __future__ import annotations

import json
import os
import time
from collections.abc import Mapping, Sequence
from pathlib import Path
from typing import Protocol

import httpx

from contracts.interfaces import AgentUnavailable

DEFAULT_BASE_URL = "https://openrouter.ai/api/v1"
DEFAULT_TIMEOUT_SECONDS = 20.0
MAX_RESPONSE_BYTES = 256_000


class Model(Protocol):
    def complete(self, messages: Sequence[Mapping[str, str]]) -> str:
        """Return the raw text of the answer, or raise AgentUnavailable."""


class UnconfiguredModel:
    def complete(self, messages: Sequence[Mapping[str, str]]) -> str:
        raise AgentUnavailable("no model is configured: set LLM_API_KEY and LLM_MODEL")


class ChatModel:
    """OpenAI-compatible chat completions, OpenRouter by default."""

    def __init__(
        self,
        api_key: str,
        model: str,
        *,
        base_url: str = DEFAULT_BASE_URL,
        timeout: float = DEFAULT_TIMEOUT_SECONDS,
        client: httpx.Client | None = None,
    ) -> None:
        self._api_key = api_key
        self._model = model
        self._url = f"{base_url.rstrip('/')}/chat/completions"
        self._timeout = timeout
        self._client = client or httpx.Client()

    def complete(self, messages: Sequence[Mapping[str, str]]) -> str:
        # httpx times out each read. The deadline also stops a server that keeps trickling bytes.
        deadline = time.monotonic() + self._timeout
        data = bytearray()
        try:
            with self._client.stream(
                "POST",
                self._url,
                headers={"Authorization": f"Bearer {self._api_key}"},
                json={
                    "model": self._model,
                    "messages": [dict(m) for m in messages],
                    "response_format": {"type": "json_object"},
                    "temperature": 0,
                },
                timeout=self._timeout,
            ) as response:
                response.raise_for_status()
                for chunk in response.iter_bytes():
                    data += chunk
                    if time.monotonic() > deadline:
                        raise AgentUnavailable("model call passed the deadline")
                    if len(data) > MAX_RESPONSE_BYTES:
                        raise AgentUnavailable("model answer is too large")
            content = json.loads(bytes(data))["choices"][0]["message"]["content"]
        except AgentUnavailable:
            raise
        except Exception as exc:
            # "from None": a transport error message can quote the Authorization header.
            raise AgentUnavailable(f"model call failed: {type(exc).__name__}") from None
        if not isinstance(content, str):
            raise AgentUnavailable("model answer has no text")
        return content


class RecordedModel:
    """Replays answers for CI. The file maps the customer text to the model output."""

    def __init__(self, path: Path) -> None:
        self._answers: dict[str, object] = json.loads(path.read_text(encoding="utf-8"))

    def complete(self, messages: Sequence[Mapping[str, str]]) -> str:
        text = json.loads(messages[-1]["content"])["customer_message"]
        if text not in self._answers:
            raise AgentUnavailable("no recorded answer for this message")
        return json.dumps(self._answers[text])


def model_from_env(env: Mapping[str, str] | None = None) -> Model:
    """A recorded file wins only when it is set on purpose. There is no silent fallback to it."""
    env = os.environ if env is None else env
    recorded = env.get("LLM_RECORDED_FILE")
    if recorded:
        return RecordedModel(Path(recorded))
    key, model = env.get("LLM_API_KEY"), env.get("LLM_MODEL")
    if not key or not model:
        return UnconfiguredModel()
    return ChatModel(
        key,
        model,
        base_url=env.get("LLM_BASE_URL") or DEFAULT_BASE_URL,
        timeout=float(env.get("LLM_TIMEOUT_SECONDS") or DEFAULT_TIMEOUT_SECONDS),
    )
