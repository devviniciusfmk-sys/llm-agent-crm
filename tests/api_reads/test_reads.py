"""Sign-in, roles and reads against a real PostgreSQL."""
from __future__ import annotations

import psycopg
import pytest
from fastapi import FastAPI
from fastapi.testclient import TestClient

from app.api import reads
from app.api.deps import ApiRoute, Writer
from app.db.passwords import hash_password, verify_password

PASSWORD = "correct horse"
PASSWORD_HASH = hash_password(PASSWORD)


@pytest.fixture
def ids(database_url, monkeypatch):
    """Avery and Ben sell, Morgan manages. One deal each, one with no owner, one archived."""
    monkeypatch.setenv("DATABASE_URL", database_url)
    reads._failures.clear()
    out: dict[str, int] = {}
    with psycopg.connect(database_url) as conn:

        def add(key, sql, *params):
            out[key] = conn.execute(sql + " RETURNING id", params).fetchone()[0]
            return out[key]

        for name, role in [("avery", "seller"), ("ben", "seller"), ("morgan", "manager")]:
            add(name, "INSERT INTO users (email, name, password_hash, role) VALUES (%s,%s,%s,%s)",
                f"{name}@demo.test", name.title(), PASSWORD_HASH, role)
        stage = conn.execute("SELECT id FROM stages WHERE key = 'new'").fetchone()[0]
        for n, (key, owner, archived) in enumerate([
            ("avery", out["avery"], False), ("ben", out["ben"], False),
            ("free", None, False), ("old", out["avery"], True),
        ]):
            contact = add(f"contact_{key}", "INSERT INTO contacts (phone, name) VALUES (%s,%s)",
                          f"+160855501{n:02}", key)
            conversation = add(
                f"conv_{key}",
                "INSERT INTO conversations (contact_id, last_inbound_at) VALUES (%s, now())", contact)
            message = add(
                f"msg_{key}",
                """INSERT INTO messages (conversation_id, direction, author, body, status)
                   VALUES (%s, 'in', 'customer', %s, 'received')""",
                conversation, f"send the proposal {key}")
            deal = add(
                f"deal_{key}",
                """INSERT INTO deals (contact_id, title, value_cents, stage_id, position, owner_id,
                                      archived_at)
                   VALUES (%s,%s,%s,%s,%s,%s, CASE WHEN %s THEN now() END)""",
                contact, key, 100 * (n + 1), stage, n, owner, archived)
            add(f"proposal_{key}",
                """INSERT INTO proposals (contact_id, deal_id, deal_version, conversation_id,
                     evidence_message_id, evidence_quote, action, before, after)
                   VALUES (%s,%s,1,%s,%s,'send the proposal','set_value',
                           '{"value_cents": 1}', '{"value_cents": 2}')""",
                contact, deal, conversation, message)
        for key in ("first", "last"):
            add(f"event_{key}",
                """INSERT INTO deal_events (deal_id, actor, user_id, action, after)
                   VALUES (%s, 'user', %s, 'set_value', '{"value_cents": 100}')""",
                out["deal_avery"], out["avery"])
    return out


def make_app() -> FastAPI:
    app = FastAPI()
    app.include_router(reads.router)
    probe = type(reads.router)(route_class=ApiRoute)

    @probe.post("/probe")
    def write(user: Writer):
        return {"id": user.id}

    app.include_router(probe)
    return app


def client_for(name: str | None = None) -> TestClient:
    client = TestClient(make_app(), base_url="https://testserver")
    if name:
        response = client.post(
            "/api/login", json={"email": f"{name}@demo.test", "password": PASSWORD})
        assert response.status_code == 200, response.text
        client.headers["X-CSRF-Token"] = response.json()["csrf_token"]
    return client


def board_titles(client: TestClient) -> list[str]:
    stages = client.get("/api/board").json()["stages"]
    return [deal["title"] for stage in stages for deal in stage["deals"]]


def test_password_hash():
    assert verify_password(PASSWORD, PASSWORD_HASH)
    assert not verify_password("wrong", PASSWORD_HASH)
    assert not verify_password(PASSWORD, "plain text")


def test_login_cookie_session_logout(ids, database_url):
    client = client_for()
    response = client.post("/api/login", json={"email": " AVERY@demo.test ", "password": PASSWORD})
    cookie = response.headers["set-cookie"].lower()
    assert "httponly" in cookie and "secure" in cookie and "samesite=lax" in cookie
    assert response.json()["user"] == {"id": ids["avery"], "name": "Avery", "role": "seller"}
    token = response.json()["csrf_token"]
    assert client.get("/api/session").json()["csrf_token"] == token
    with psycopg.connect(database_url) as conn:
        stored = conn.execute("SELECT token_hash FROM sessions").fetchone()[0]
    assert bytes(stored) != client.cookies["crm_session"].encode()

    assert client.post("/api/logout").status_code == 403
    assert client.post("/probe", headers={"X-CSRF-Token": "no"}).json()["code"] == "bad_csrf"
    assert client.post("/probe", headers={"X-CSRF-Token": token}).status_code == 200
    old_cookie = client.cookies["crm_session"]
    assert client.post("/api/logout", headers={"X-CSRF-Token": token}).status_code == 204
    client.cookies.set("crm_session", old_cookie)
    assert client.get("/api/session").status_code == 401


def test_bad_credentials_then_blocked(ids):
    client = client_for()
    body = {"email": "avery@demo.test", "password": "wrong"}
    unknown = client.post("/api/login", json={**body, "email": "nobody@demo.test"})
    assert unknown.status_code == 401
    for _ in range(reads.MAX_FAILURES):
        response = client.post("/api/login", json=body)
        assert (response.status_code, response.json()) == (401, unknown.json())
    blocked = client.post("/api/login", json={**body, "password": PASSWORD})
    assert (blocked.status_code, blocked.json()["code"]) == (429, "too_many_attempts")


def test_invalid_body_does_not_echo_password(ids):
    response = client_for().post("/api/login", json={"password": PASSWORD})
    assert response.status_code == 422
    assert PASSWORD not in response.text


@pytest.mark.parametrize("path", [
    "/api/session", "/api/board", "/api/deals/1", "/api/proposals", "/api/conversations",
    "/api/conversations/1/messages",
])
def test_reads_need_a_session(ids, path):
    assert client_for().get(path).status_code == 401


def test_expired_session(ids, database_url):
    client = client_for("avery")
    with psycopg.connect(database_url) as conn:
        conn.execute("UPDATE sessions SET expires_at = now() - interval '1 second'")
    assert client.get("/api/board").status_code == 401


def test_seller_does_not_see_the_deal_of_another(ids):
    avery = client_for("avery")
    assert board_titles(avery) == ["avery", "free"]
    assert avery.get(f"/api/deals/{ids['deal_ben']}").status_code == 404
    assert avery.get("/api/deals/999999").json() == avery.get(f"/api/deals/{ids['deal_ben']}").json()
    assert sorted(p["deal"]["title"] for p in avery.get("/api/proposals").json()) == [
        "avery", "free", "old"]
    listed = {c["id"] for c in avery.get("/api/conversations").json()}
    assert listed == {ids["conv_avery"], ids["conv_free"], ids["conv_old"]}
    assert avery.get(f"/api/conversations/{ids['conv_ben']}/messages").status_code == 404
    assert board_titles(client_for("morgan")) == ["avery", "ben", "free"]
    assert len(client_for("morgan").get("/api/conversations").json()) == 4


def test_assignee_sees_the_conversation_but_not_the_deal(ids, database_url):
    with psycopg.connect(database_url) as conn:
        conn.execute("UPDATE conversations SET assignee_id = %s WHERE id = %s",
                     (ids["avery"], ids["conv_ben"]))
    avery = client_for("avery")
    messages = avery.get(f"/api/conversations/{ids['conv_ben']}/messages")
    assert [m["body"] for m in messages.json()] == ["send the proposal ben"]
    assert avery.get(f"/api/deals/{ids['deal_ben']}").status_code == 404
    assert "ben" not in board_titles(avery)


def test_board_and_deal_shapes(ids, database_url):
    with psycopg.connect(database_url) as conn:
        conn.execute(
            """INSERT INTO tasks (deal_id, title, due_at, created_by)
               VALUES (%s, 'call back', now() + interval '1 day', 'agent')""", (ids["deal_avery"],))
    avery = client_for("avery")
    board = avery.get("/api/board").json()
    assert [s["key"] for s in board["stages"]] == [
        "new", "qualifying", "proposal", "negotiation", "won", "lost"]
    assert board["stages"][0]["total_cents"] == 400
    assert [u["name"] for u in board["users"]] == ["Avery", "Ben", "Morgan"]
    deal = board["stages"][0]["deals"][0]
    assert set(deal) == {
        "id", "title", "value_cents", "currency", "stage_id", "version", "stage_entered_at",
        "contact", "owner_id", "conversation_id", "pending_proposals", "next_task_due_at"}
    assert deal["pending_proposals"] == 1 and deal["next_task_due_at"]
    assert deal["conversation_id"] == ids["conv_avery"]
    assert set(deal["contact"]) == {"id", "name", "phone", "opted_out"}

    detail = avery.get(f"/api/deals/{ids['deal_avery']}").json()
    assert [e["can_undo"] for e in detail["events"]] == [False, True]
    assert detail["events"][0]["user_name"] == "Avery"
    assert detail["tasks"][0]["title"] == "call back"


def test_proposal_and_conversation_shapes(ids):
    avery = client_for("avery")
    proposal = avery.get("/api/proposals").json()[0]
    assert set(proposal) == {
        "id", "deal", "action", "before", "after", "evidence", "status", "created_at"}
    assert proposal["evidence"]["quote"] in proposal["evidence"]["body"]
    assert avery.get("/api/proposals?status=approved").json() == []
    assert avery.get("/api/proposals?status=nope").status_code == 422
    conversation = avery.get("/api/conversations").json()[0]
    assert set(conversation) == {
        "id", "contact", "mode", "assignee_id", "window_open_until", "last_message"}
    assert conversation["window_open_until"]
    assert conversation["last_message"]["author"] == "customer"


def test_messages_pages_of_50_and_closed_window(ids, database_url):
    conv = ids["conv_avery"]
    with psycopg.connect(database_url) as conn:
        conn.execute(
            """INSERT INTO messages (conversation_id, direction, author, body, status)
               SELECT %s, 'out', 'agent', 'm' || n, 'sent' FROM generate_series(1, 55) n""", (conv,))
        conn.execute(
            "UPDATE conversations SET last_inbound_at = now() - interval '25 hours' WHERE id = %s",
            (conv,))
    avery = client_for("avery")
    page = avery.get(f"/api/conversations/{conv}/messages").json()
    assert [m["body"] for m in page] == [f"m{n}" for n in range(6, 56)]
    older = avery.get(f"/api/conversations/{conv}/messages?before={page[0]['id']}").json()
    assert [m["body"] for m in older] == ["send the proposal avery", "m1", "m2", "m3", "m4", "m5"]
    listed = {c["id"]: c for c in avery.get("/api/conversations").json()}
    assert listed[conv]["window_open_until"] is None


def test_created_deal_can_be_undone(ids, database_url):
    with psycopg.connect(database_url) as conn:
        conn.execute(
            """INSERT INTO deal_events (deal_id, actor, action, after)
               VALUES (%s, 'agent', 'created', '{}')""", (ids["deal_free"],))
    events = client_for("avery").get(f"/api/deals/{ids['deal_free']}").json()["events"]
    assert [e["can_undo"] for e in events] == [True]


@pytest.mark.parametrize("key,seller_of_another_sees", [("avery", False), ("free", True)])
def test_archiving_keeps_the_conversation(ids, database_url, key, seller_of_another_sees):
    with psycopg.connect(database_url) as conn:
        conn.execute("UPDATE deals SET archived_at = now() WHERE id = %s", (ids[f"deal_{key}"],))
    conv = ids[f"conv_{key}"]
    avery = client_for("avery")
    assert avery.get(f"/api/conversations/{conv}/messages").status_code == 200
    assert avery.get(f"/api/deals/{ids[f'deal_{key}']}").json()["deal"]["conversation_id"] == conv
    ben = client_for("ben")
    status = ben.get(f"/api/conversations/{conv}/messages").status_code
    assert status == (200 if seller_of_another_sees else 404)


def test_login_limit_tracks_a_bounded_number_of_keys(monkeypatch):
    monkeypatch.setattr(reads, "MAX_TRACKED_KEYS", 2)
    monkeypatch.setattr(reads, "_failures", {})
    for email in ("a", "b", "a", "c"):
        reads._take_attempt((email, "ip"))
    # "b" had the oldest last attempt, so it made room for "c".
    assert list(reads._failures) == [("a", "ip"), ("c", "ip")]
