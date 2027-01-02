"""The session says whether replies are recorded ones, so the screen can tell there is no AI."""
from __future__ import annotations

from pathlib import Path

import pytest
import yaml

from tests.api_reads.test_reads import PASSWORD, client_for, ids  # noqa: F401

ROOT = Path(__file__).resolve().parents[2]


@pytest.mark.parametrize(
    ("env", "expected"),
    [
        ({}, False),
        ({"LLM_MODEL": "some-real-model"}, False),
        ({"LLM_MODEL": "fake"}, True),
        ({"LLM_RECORDED_FILE": "replies.json"}, True),
        ({"LLM_RECORDED_FILE": "replies.json", "LLM_MODEL": "some-real-model"}, True),
    ],
)
def test_login_and_session_say_if_replies_are_recorded(ids, monkeypatch, env, expected):  # noqa: F811
    for name in ("LLM_MODEL", "LLM_RECORDED_FILE"):
        monkeypatch.delenv(name, raising=False)
    for name, value in env.items():
        monkeypatch.setenv(name, value)
    client = client_for()
    login = client.post("/api/login", json={"email": "avery@demo.test", "password": PASSWORD})
    assert login.json()["recorded_replies"] is expected
    assert client.get("/api/session").json()["recorded_replies"] is expected


def test_contract_and_compose_carry_the_flag_without_the_key():
    contract = yaml.safe_load((ROOT / "contracts/openapi.yaml").read_text())
    session = contract["components"]["responses"]["Session"]["content"]["application/json"]["schema"]
    assert "recorded_replies" in session["required"]
    assert session["properties"]["recorded_replies"] == {"type": "boolean"}
    services = yaml.safe_load((ROOT / "compose.yaml").read_text())["services"]
    api = services["api"]["environment"]
    assert api["LLM_MODEL"] == services["worker"]["environment"]["LLM_MODEL"]
    assert "LLM_API_KEY" not in api
