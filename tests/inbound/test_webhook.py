"""Signed intake. The worker is not running: nothing here sends a reply."""
import hashlib
import hmac
import json
import secrets

import psycopg
import pytest
from fastapi.testclient import TestClient
from psycopg.rows import dict_row

from app.main import create_app
from tests.inbound.rule_examples import (
    AMBIGUOUS_STOP_PT,
    NEGATED_STOP_PT,
    OPT_OUT_PT,
    REQUEST_PERSON_PT,
)


def _digits() -> str:
    return "55119" + f"{secrets.randbelow(100_000_000):08d}"


def _payload(body, sender, provider_id, *, user_id=None, kind="text"):
    message = {"id": provider_id, "type": kind}
    if kind == "text":
        message["text"] = {"body": body}
    elif kind == "audio":
        message["audio"] = {"id": "media-1"}
    if sender:
        message["from"] = sender
    if user_id:
        message["from_user_id"] = user_id
    contact = {"profile": {"name": "Demo"}}
    if sender:
        contact["wa_id"] = sender
    if user_id:
        contact["user_id"] = user_id
    return {
        "object": "whatsapp_business_account",
        "entry": [
            {
                "changes": [
                    {
                        "field": "messages",
                        "value": {"contacts": [contact], "messages": [message]},
                    }
                ]
            }
        ],
    }


@pytest.fixture
def secret():
    return secrets.token_hex(16)


@pytest.fixture
def client(monkeypatch, secret, database_url):
    monkeypatch.setenv("WHATSAPP_APP_SECRET", secret)
    monkeypatch.setenv("DATABASE_URL", database_url)
    monkeypatch.delenv("SIMULATOR", raising=False)
    return TestClient(create_app())


def _signed(client, secret, event):
    raw = json.dumps(event).encode()
    mac = hmac.new(secret.encode(), raw, hashlib.sha256).hexdigest()
    return client.post(
        "/webhook",
        content=raw,
        headers={"X-Hub-Signature-256": "sha256=" + mac},
    )


def _state(url, key):
    with psycopg.connect(url, row_factory=dict_row) as conn:
        rows = conn.execute(
            """
            SELECT c.phone, c.wa_user_id, c.opted_out_at IS NOT NULL AS opted, v.mode,
                   (SELECT count(*) FROM messages m
                    WHERE m.conversation_id = v.id AND m.direction = 'out') AS outbound,
                   (SELECT count(*) FROM messages m WHERE m.conversation_id = v.id) AS messages,
                   (SELECT count(*) FROM jobs j
                    JOIN messages m ON m.id = j.message_id
                    WHERE m.conversation_id = v.id) AS jobs,
                   (SELECT m.body FROM messages m
                    WHERE m.conversation_id = v.id ORDER BY m.id DESC LIMIT 1) AS last_body
            FROM contacts c
            JOIN conversations v ON v.contact_id = c.id
            WHERE c.phone = %s OR c.wa_user_id = %s
            """,
            (key, key),
        ).fetchall()
        total = conn.execute("SELECT count(*) AS n FROM contacts").fetchone()["n"]
    return rows, total


def test_handshake(monkeypatch):
    token = secrets.token_hex(8)
    monkeypatch.setenv("WHATSAPP_VERIFY_TOKEN", token)
    client = TestClient(create_app())
    params = {"hub.mode": "subscribe", "hub.verify_token": token, "hub.challenge": "000123"}
    assert client.get("/webhook", params=params).text == "000123"
    params["hub.verify_token"] = "incorrect"
    assert client.get("/webhook", params=params).status_code == 403


@pytest.mark.parametrize("headers", [{}, {"X-Hub-Signature-256": "sha256=" + "ab" * 32}])
def test_bad_signature_is_401_and_stores_nothing(client, secret, database_url, headers):
    response = client.post("/webhook", content=b"not-json", headers=headers)
    assert response.status_code == 401
    assert _state(database_url, "+5500000000000")[1] == 0


def test_missing_secret_is_503(monkeypatch, database_url):
    monkeypatch.delenv("WHATSAPP_APP_SECRET", raising=False)
    monkeypatch.setenv("DATABASE_URL", database_url)
    client = TestClient(create_app())
    assert client.post("/webhook", content=b"{}").status_code == 503


def test_status_callback_stores_nothing(client, secret, database_url):
    event = _payload("", "5511900000000", "ignored")
    event["entry"][0]["changes"][0]["value"] = {"statuses": [{"id": "wamid.demo", "status": "sent"}]}
    response = _signed(client, secret, event)
    assert response.status_code == 200
    assert response.json() == {"stored": 0}
    assert _state(database_url, "+5511900000000")[1] == 0


def test_replay_stores_one_message_and_one_job(client, secret, database_url):
    sender = _digits()
    event = _payload("hi", sender, "wamid.once")
    assert _signed(client, secret, event).json() == {"stored": 1}
    assert _signed(client, secret, event).json() == {"stored": 0}
    rows, total = _state(database_url, "+" + sender)
    assert total == 1
    assert rows[0]["phone"] == "+" + sender
    assert rows[0]["messages"] == 1
    assert rows[0]["jobs"] == 1
    assert rows[0]["outbound"] == 0


def test_simulator_is_off_by_default_and_on_uses_the_webhook(client, monkeypatch, database_url):
    sender = _digits()
    body = {"phone": sender, "body": "hi", "provider_message_id": "sim-1"}
    assert client.post("/simulator/messages", json=body).status_code == 404
    monkeypatch.setenv("SIMULATOR", "1")
    turned_on = TestClient(create_app())
    accepted = turned_on.post("/simulator/messages", json=body)
    assert accepted.status_code == 202
    assert accepted.json() == {"stored": 1}
    again = turned_on.post("/simulator/messages", json=body)
    assert again.status_code == 202
    assert again.json() == {"stored": 0}
    rows, _total = _state(database_url, "+" + sender)
    assert rows[0]["phone"] == "+" + sender
    assert rows[0]["messages"] == 1


def test_formatted_phone_is_stored_with_a_plus(client, monkeypatch, database_url):
    monkeypatch.setenv("SIMULATOR", "1")
    turned_on = TestClient(create_app())
    response = turned_on.post(
        "/simulator/messages",
        json={"phone": "+1 (608) 555-0198", "body": "hi", "name": "Avery"},
    )
    assert response.status_code == 202
    rows, _total = _state(database_url, "+16085550198")
    assert rows[0]["phone"] == "+16085550198"


def test_user_id_without_phone_stays_a_separate_key(client, secret, database_url):
    event = _payload("hi", None, "wamid.user", user_id="usr.avery")
    assert _signed(client, secret, event).status_code == 200
    rows, _total = _state(database_url, "usr.avery")
    assert rows[0]["phone"] is None
    assert rows[0]["wa_user_id"] == "usr.avery"
    assert rows[0]["mode"] == "agent"


def test_conflicting_keys_are_not_merged_and_call_a_person(client, secret, database_url):
    phone = _digits()
    assert _signed(client, secret, _payload("first", phone, "wamid.a")).status_code == 200
    assert _signed(
        client, secret, _payload("second", None, "wamid.b", user_id="usr.other")
    ).status_code == 200
    mixed = _payload("hello again", phone, "wamid.c", user_id="usr.other")
    assert _signed(client, secret, mixed).json() == {"stored": 1}
    phone_rows, total = _state(database_url, "+" + phone)
    user_rows, _same_total = _state(database_url, "usr.other")
    assert total == 2
    assert phone_rows[0]["wa_user_id"] is None
    assert phone_rows[0]["mode"] == "human"
    assert phone_rows[0]["last_body"] == "hello again"
    assert user_rows[0]["phone"] is None
    assert user_rows[0]["messages"] == 1


def test_same_person_can_gain_a_user_id(client, secret, database_url):
    phone = _digits()
    _signed(client, secret, _payload("hi", phone, "wamid.1"))
    both = _payload("still me", phone, "wamid.2", user_id="usr.same")
    assert _signed(client, secret, both).json() == {"stored": 1}
    rows, total = _state(database_url, "+" + phone)
    assert total == 1
    assert rows[0]["wa_user_id"] == "usr.same"
    assert rows[0]["messages"] == 2


@pytest.mark.parametrize("kind,body", [("audio", "[audio]"), ("image", "[image]"), ("sticker", "[sticker]")])
def test_media_is_stored_and_calls_a_person(client, secret, database_url, kind, body):
    phone = _digits()
    event = _payload("", phone, f"wamid.{kind}", kind=kind)
    assert _signed(client, secret, event).json() == {"stored": 1}
    rows, _total = _state(database_url, "+" + phone)
    assert rows[0]["last_body"] == body
    assert rows[0]["mode"] == "human"
    assert rows[0]["opted"] is False
    assert rows[0]["outbound"] == 0
    assert rows[0]["jobs"] == 1


def test_opt_out_sticks_and_the_next_message_calls_a_person(client, secret, database_url):
    phone = _digits()
    _signed(client, secret, _payload(OPT_OUT_PT, phone, "wamid.1"))
    first, _total = _state(database_url, "+" + phone)
    assert first[0]["opted"] is True
    assert first[0]["mode"] == "agent"
    assert first[0]["outbound"] == 0
    _signed(client, secret, _payload("How much is the plan?", phone, "wamid.2"))
    second, _total = _state(database_url, "+" + phone)
    assert second[0]["opted"] is True
    assert second[0]["mode"] == "human"
    assert second[0]["outbound"] == 0
    assert second[0]["messages"] == 2
    assert second[0]["jobs"] == 2


def test_attendant_request_stays_silent(client, secret, database_url):
    phone = _digits()
    _signed(client, secret, _payload(REQUEST_PERSON_PT, phone, "wamid.1"))
    _signed(client, secret, _payload("How much is the plan?", phone, "wamid.2"))
    rows, _total = _state(database_url, "+" + phone)
    assert rows[0]["mode"] == "human"
    assert rows[0]["opted"] is False
    assert rows[0]["outbound"] == 0
    assert rows[0]["jobs"] == 2


def test_negated_stop_and_price_question_stay_with_the_agent(client, secret, database_url):
    phone = _digits()
    for index, text in enumerate((NEGATED_STOP_PT, "I have a question about the price.")):
        _signed(client, secret, _payload(text, phone, f"wamid.{index}"))
    rows, _total = _state(database_url, "+" + phone)
    assert rows[0]["mode"] == "agent"
    assert rows[0]["opted"] is False
    assert rows[0]["outbound"] == 0


def test_ambiguous_stop_does_not_unsubscribe(client, secret, database_url):
    phone = _digits()
    texts = (
        AMBIGUOUS_STOP_PT,
        "How much is it?",
        "I want to buy",
    )
    for index, text in enumerate(texts):
        _signed(client, secret, _payload(text, phone, f"wamid.{index}"))
        rows, _total = _state(database_url, "+" + phone)
        assert rows[0]["mode"] == "human"
        assert rows[0]["opted"] is False
        assert rows[0]["outbound"] == 0
