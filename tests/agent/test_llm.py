"""Providers, over a mock transport. No real model is called."""

from __future__ import annotations

import json

import httpx
import pytest

from app.agent.llm import ChatModel, RecordedModel, UnconfiguredModel, model_from_env
from contracts.interfaces import AgentUnavailable

MESSAGES = [{"role": "user", "content": json.dumps({"customer_message": "oi"})}]


def chat(handler, **kwargs) -> ChatModel:
    return ChatModel("test-key", "test-model", client=httpx.Client(transport=httpx.MockTransport(handler)), **kwargs)


def test_reads_the_answer_text():
    def handler(request: httpx.Request) -> httpx.Response:
        body = json.loads(request.content)
        assert request.url.path == "/api/v1/chat/completions"
        assert body["response_format"] == {"type": "json_object"}
        return httpx.Response(200, json={"choices": [{"message": {"content": "{}"}}]})

    assert chat(handler).complete(MESSAGES) == "{}"


@pytest.mark.parametrize(
    "response",
    [
        httpx.Response(429, json={}),
        httpx.Response(500, text="x"),
        httpx.Response(200, text="not json"),
        httpx.Response(200, json={"choices": []}),
        httpx.Response(200, json={"choices": [{"message": {"content": None}}]}),
        httpx.Response(200, content=b"x" * 300_000),
    ],
)
def test_bad_responses_raise_agent_unavailable(response):
    with pytest.raises(AgentUnavailable):
        chat(lambda request: response).complete(MESSAGES)


def test_timeout_raises_agent_unavailable_without_the_key():
    def handler(request: httpx.Request) -> httpx.Response:
        raise httpx.ReadTimeout("Bearer test-key", request=request)

    with pytest.raises(AgentUnavailable) as error:
        chat(handler).complete(MESSAGES)
    assert "test-key" not in str(error.value)
    assert error.value.__suppress_context__


def test_trickling_answer_passes_the_deadline():
    with pytest.raises(AgentUnavailable, match="deadline"):
        chat(lambda request: httpx.Response(200, content=iter([b" ", b" "])), timeout=-1).complete(MESSAGES)


def test_recorded_answers_replay_and_miss(tmp_path):
    path = tmp_path / "answers.json"
    path.write_text(json.dumps({"oi": {"intent": "other"}}), encoding="utf-8")
    model = RecordedModel(path)
    assert json.loads(model.complete(MESSAGES)) == {"intent": "other"}
    with pytest.raises(AgentUnavailable):
        model.complete([{"role": "user", "content": json.dumps({"customer_message": "tchau"})}])


def test_provider_from_env(tmp_path):
    assert isinstance(model_from_env({}), UnconfiguredModel)
    assert isinstance(model_from_env({"LLM_API_KEY": "k"}), UnconfiguredModel)
    assert isinstance(model_from_env({"LLM_API_KEY": "k", "LLM_MODEL": "m"}), ChatModel)
    path = tmp_path / "a.json"
    path.write_text("{}", encoding="utf-8")
    assert isinstance(model_from_env({"LLM_RECORDED_FILE": str(path)}), RecordedModel)
