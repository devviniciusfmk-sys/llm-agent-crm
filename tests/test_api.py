import hashlib
import hmac
import json
import secrets

import pytest
from fastapi.testclient import TestClient

from app import main
from app.queue import enqueue, run_once
from tests.test_queue import FakeDB

client = TestClient(main.app)


def notification(body, provider_id):
    return {"object": "whatsapp_business_account", "entry": [{"changes": [{
        "field": "messages", "value": {
            "contacts": [{"wa_id": "demo", "profile": {"name": "Demo"}}],
            "messages": [{"from": "demo", "id": provider_id, "type": "text", "text": {"body": body}}],
        },
    }]}]}


@pytest.fixture
def signed_post(monkeypatch):
    key = secrets.token_hex()
    monkeypatch.setenv("WHATSAPP_APP_SECRET", key)

    def post(event):
        raw = json.dumps(event).encode()
        mac = hmac.new(key.encode(), raw, hashlib.sha256).hexdigest()
        return client.post("/webhook", content=raw, headers={"X-Hub-Signature-256": "sha256=" + mac})
    return post


def test_handshake(monkeypatch):
    token = secrets.token_hex()
    params = {"hub.mode": "subscribe", "hub.verify_token": token, "hub.challenge": "000123"}
    monkeypatch.setenv("WHATSAPP_VERIFY_TOKEN", token)
    assert client.get("/webhook", params=params).text == "000123"
    params["hub.verify_token"] = "incorrect"
    assert client.get("/webhook", params=params).status_code == 403


@pytest.mark.parametrize("headers", [{}, {"X-Hub-Signature-256": "sha256=" + "0" * 64}])
def test_unsigned_or_invalid_request_is_refused_before_parsing(headers, signed_post):
    assert client.post("/webhook", content=b"invalid", headers=headers).status_code == 401


def test_missing_configuration(monkeypatch):
    monkeypatch.delenv("WHATSAPP_APP_SECRET", raising=False)
    assert client.post("/webhook", content=b"{}").status_code == 503


@pytest.mark.parametrize("first,sales_replies", [
    ("parar", 0), ("quero falar com um atendente", 0),
    ("não quero parar, quero comprar", 1), ("tenho uma dúvida sobre o preço", 1),
])
def test_delivery_replay_and_next_turn(monkeypatch, signed_post, first, sales_replies):
    db = FakeDB()
    monkeypatch.setattr(main, "enqueue", lambda messages: enqueue(messages, conn=db))
    event = notification(first, "wamid.first")
    assert signed_post(event).json() == {"enqueued": 1}
    assert signed_post(event).json() == {"enqueued": 0}
    assert signed_post(notification("quanto custa o plano?", "wamid.second")).json() == {"enqueued": 1}
    assert run_once(conn=db)
    assert run_once(conn=db)
    assert not run_once(conn=db)
    assert all(job["status"] == "done" for job in db.jobs.values())
    replies = [m for m in db.messages.values() if m["direction"] == "outbound"]
    assert len(replies) == 1 + sales_replies
    if sales_replies:
        assert all("demo" in m["body"].lower() for m in replies)
    else:
        assert db.conversations[1]["mode"] == "human"


def test_status_only_is_acknowledged(signed_post):
    event = notification("", "unused")
    event["entry"][0]["changes"][0]["value"] = {"statuses": [{"id": "wamid.demo"}]}
    assert signed_post(event).json() == {"enqueued": 0}
