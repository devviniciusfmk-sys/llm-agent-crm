"""Live API tests with PostgreSQL for replies, takeover, tasks and metrics."""
from __future__ import annotations

from contextlib import nullcontext
from datetime import UTC, datetime, timedelta
from types import SimpleNamespace

import pytest

from app.api import live
from tests.api_live.harness import Client, Db, make_app


@pytest.fixture
def env(database_url, monkeypatch):
    monkeypatch.setenv("DATABASE_URL", database_url)
    db = Db(database_url)
    app = make_app()
    avery, ben, boss = db.user("avery", "seller"), db.user("ben", "seller"), db.user("boss", "manager")
    yield {
        "db": db, "avery": avery, "ben": ben, "boss": boss,
        "as_": lambda u: Client(app, u), "anon": Client(app, None), "app": app,
    }


def human_conversation(env, assignee="avery", **kw):
    db = env["db"]
    contact = db.contact("Customer", kw.pop("opted_out", False))
    return contact, db.conversation(contact, mode="human", assignee=env[assignee]["id"], **kw)


def test_requires_session_and_csrf(env):
    _, conv = human_conversation(env)
    assert env["anon"].sync("POST", f"/api/conversations/{conv}/messages", {"body": "hi"})[0] == 401
    bad = Client(env["app"], {**env["avery"], "csrf": "wrong"})
    status, body = bad.sync("POST", f"/api/conversations/{conv}/messages", {"body": "hi"})
    assert (status, body["code"]) == (403, "bad_csrf")
    assert env["db"].one("SELECT count(*) n FROM messages")["n"] == 0


def test_reply_is_queued_with_a_send_job(env):
    _, conv = human_conversation(env)
    status, body = env["as_"](env["avery"]).sync("POST", f"/api/conversations/{conv}/messages", {"body": "Hello!"})
    assert status == 202
    assert (body["direction"], body["author"], body["status"], body["body"]) == ("out", "user", "queued", "Hello!")
    job = env["db"].one("SELECT kind, status, message_id FROM jobs")
    assert (job["kind"], job["status"], job["message_id"]) == ("send_message", "queued", body["id"])
    assert env["db"].one("SELECT user_id FROM messages WHERE id = %s", (body["id"],))["user_id"] == env["avery"]["id"]


@pytest.mark.parametrize("body", ["", "   ", "x" * 4097])
def test_reply_validates_body(env, body):
    _, conv = human_conversation(env)
    status, data = env["as_"](env["avery"]).sync("POST", f"/api/conversations/{conv}/messages", {"body": body})
    assert (status, data["code"]) == (422, "invalid_request")


def test_reply_refusals(env):
    db = env["db"]
    avery = env["as_"](env["avery"])
    contact = db.contact("A")
    db.deal(contact, owner=None)  # a seller sees a conversation through a deal or as attendant
    agent_conv = db.conversation(contact, mode="agent")
    assert avery.sync("POST", f"/api/conversations/{agent_conv}/messages", {"body": "hi"})[1]["code"] == "agent_mode"
    _, opted = human_conversation(env, opted_out=True)
    assert avery.sync("POST", f"/api/conversations/{opted}/messages", {"body": "hi"})[1]["code"] == "opted_out"
    _, closed = human_conversation(env, inbound_ago="25 hours")
    assert avery.sync("POST", f"/api/conversations/{closed}/messages", {"body": "hi"})[1]["code"] == "window_closed"
    _, never = human_conversation(env, inbound_ago=None)
    assert avery.sync("POST", f"/api/conversations/{never}/messages", {"body": "hi"})[1]["code"] == "window_closed"
    other, taken = human_conversation(env, assignee="ben")
    db.deal(other, owner=None)  # avery sees it, but ben is the attendant
    status, data = avery.sync("POST", f"/api/conversations/{taken}/messages", {"body": "hi"})
    assert (status, data["code"]) == (409, "not_assignee")
    assert db.one("SELECT count(*) n FROM messages")["n"] == 0
    assert db.one("SELECT count(*) n FROM jobs")["n"] == 0
    # a manager may step in
    assert env["as_"](env["boss"]).sync("POST", f"/api/conversations/{taken}/messages", {"body": "hi"})[0] == 202


def test_seller_cannot_reach_what_belongs_to_another_seller(env):
    db = env["db"]
    contact = db.contact("Assigned to Avery")
    conv = db.conversation(contact, mode="human", assignee=None)
    deal = db.deal(contact, owner=env["avery"]["id"])
    task = db.one("INSERT INTO tasks (deal_id, title, due_at, created_by, user_id) "
                  "VALUES (%s, 't', now(), 'user', %s) RETURNING id", (deal, env["avery"]["id"]))["id"]
    ben = env["as_"](env["ben"])
    due = (datetime.now(UTC) + timedelta(days=1)).isoformat()
    assert ben.sync("POST", f"/api/conversations/{conv}/messages", {"body": "hi"})[0] == 404
    assert ben.sync("PUT", f"/api/conversations/{conv}/mode", {"mode": "human"})[0] == 404
    assert ben.sync("POST", f"/api/deals/{deal}/tasks", {"title": "x", "due_at": due})[0] == 404
    assert ben.sync("PUT", f"/api/tasks/{task}/done")[0] == 404
    assert db.one("SELECT done_at FROM tasks WHERE id = %s", (task,))["done_at"] is None
    assert db.one("SELECT mode FROM conversations WHERE id = %s", (conv,))["mode"] == "human"
    assert env["as_"](env["avery"]).sync("PUT", f"/api/tasks/{task}/done")[0] == 200


def test_take_over_and_give_back(env):
    db = env["db"]
    contact = db.contact("A")
    db.deal(contact, owner=None)
    conv = db.conversation(contact)
    avery, ben, boss = (env["as_"](env[n]) for n in ("avery", "ben", "boss"))
    status, data = avery.sync("PUT", f"/api/conversations/{conv}/mode", {"mode": "human"})
    assert (status, data["mode"], data["assignee_id"]) == (200, "human", env["avery"]["id"])
    assert data["contact"]["name"] == "A" and "window_open_until" in data
    assert avery.sync("PUT", f"/api/conversations/{conv}/mode", {"mode": "human"})[0] == 200  # idempotent
    status, data = ben.sync("PUT", f"/api/conversations/{conv}/mode", {"mode": "human"})
    assert (status, data["code"]) == (409, "not_assignee")
    assert ben.sync("PUT", f"/api/conversations/{conv}/mode", {"mode": "agent"})[1]["code"] == "not_assignee"
    status, data = avery.sync("PUT", f"/api/conversations/{conv}/mode", {"mode": "agent"})
    assert (status, data["mode"], data["assignee_id"]) == (200, "agent", None)
    assert boss.sync("PUT", f"/api/conversations/{conv}/mode", {"mode": "human"})[1]["assignee_id"] == env["boss"]["id"]
    assert avery.sync("PUT", f"/api/conversations/{conv}/mode", {"mode": "robot"})[0] == 422


def test_tasks(env):
    db = env["db"]
    contact = db.contact("A")
    deal = db.deal(contact, owner=env["avery"]["id"])
    avery = env["as_"](env["avery"])
    due = "2030-01-02T10:00:00-03:00"
    status, task = avery.sync("POST", f"/api/deals/{deal}/tasks", {"title": "  Call  ", "due_at": due})
    assert status == 201
    assert (task["title"], task["created_by"], task["done_at"], task["deal_id"]) == ("Call", "user", None, deal)
    assert datetime.fromisoformat(task["due_at"]) == datetime.fromisoformat(due)
    assert avery.sync("POST", f"/api/deals/{deal}/tasks", {"title": "x", "due_at": "2030-01-02T10:00:00"})[0] == 422
    assert avery.sync("POST", f"/api/deals/{deal}/tasks", {"title": " ", "due_at": due})[0] == 422
    assert avery.sync("POST", "/api/deals/99999/tasks", {"title": "x", "due_at": due})[0] == 404
    first = avery.sync("PUT", f"/api/tasks/{task['id']}/done")[1]
    assert first["done_at"] is not None
    second = avery.sync("PUT", f"/api/tasks/{task['id']}/done")[1]
    assert second["done_at"] == first["done_at"]
    assert avery.sync("PUT", "/api/tasks/99999/done")[0] == 404
    archived = db.deal(db.contact("B"), owner=None, archived=True)
    status, data = avery.sync("POST", f"/api/deals/{archived}/tasks", {"title": "x", "due_at": due})
    assert (status, data["code"]) == (409, "archived")


def test_agent_made_task_can_be_finished_by_a_person(env):
    db = env["db"]
    deal = db.deal(db.contact("A"), owner=None)
    task = db.one("INSERT INTO tasks (deal_id, title, due_at, created_by) VALUES (%s, 't', now(), 'agent') "
                  "RETURNING id", (deal,))["id"]
    status, data = env["as_"](env["ben"]).sync("PUT", f"/api/tasks/{task}/done")
    assert (status, data["created_by"]) == (200, "agent") and data["done_at"]


def test_metrics_empty(env):
    status, data = env["as_"](env["boss"]).sync("GET", "/api/metrics")
    assert status == 200
    assert data["median_first_reply_seconds"] is None and data["proposals_accepted_rate"] is None
    assert data["outbound_service_messages_month"] == 0
    assert set(data["conversion_by_stage"]) == {"new", "qualifying", "proposal", "negotiation"}
    assert set(data["idle_days_by_stage"]) == set(data["conversion_by_stage"])
    assert all(v == 0 for v in data["conversion_by_stage"].values())


def add_proposal(db, deal, conv, msg, contact, status, value, decided_by=None):
    decided = status != "pending"
    db.run(
        "INSERT INTO proposals (contact_id, deal_id, deal_version, conversation_id, evidence_message_id, "
        "evidence_quote, action, before, after, status, decided_by, decided_at) "
        "VALUES (%s, %s, 1, %s, %s, 'q', 'set_value', jsonb_build_object('value_cents', 0), "
        "jsonb_build_object('value_cents', %s), %s, %s, " + ("now()" if decided else "NULL") + ")",
        (contact, deal, conv, msg, value, status, decided_by if status in ("approved", "rejected") else None),
    )


def test_metrics_numbers_and_scope(env):
    db = env["db"]
    avery, ben = env["avery"]["id"], env["ben"]["id"]
    # Avery: one deal went new -> won, one is still in new. Ben: one deal in qualifying.
    won = db.deal(db.contact("W"), owner=avery, stage="won")
    db.run("INSERT INTO deal_events (deal_id, actor, action, after) VALUES (%s, 'system', 'created', "
           "jsonb_build_object('stage_id', (SELECT id FROM stages WHERE key = 'new')))", (won,))
    db.deal(db.contact("N"), owner=avery, stage="new")
    db.deal(db.contact("Q"), owner=ben, stage="qualifying")
    # First replies: 120 s and 300 s -> median 210 s.
    for asked, answered in (("10 minutes", "8 minutes"), ("10 minutes", "5 minutes")):
        conv = db.conversation(db.contact("R"), assignee=avery)
        db.message(conv, "in", ago=asked)
        db.message(conv, "out", ago=answered, status="delivered")
    failed = db.conversation(db.contact("F"), assignee=avery)
    db.message(failed, "in", ago="2 minutes")
    db.message(failed, "out", ago="1 minute", status="failed")  # neither a reply nor a sent message
    # Proposals on Avery's deal: 1 approved, 1 rejected, 1 expired, 1 pending -> 1 of 2 decided.
    contact = db.contact("P")
    deal = db.deal(contact, owner=avery, stage="new")
    conv = db.conversation(contact)
    msg = db.message(conv, "in")
    for value, status in ((1, "approved"), (2, "rejected"), (3, "expired")):
        add_proposal(db, deal, conv, msg, contact, status, value, avery)
    boss = env["as_"](env["boss"]).sync("GET", "/api/metrics")[1]
    assert boss["proposals_accepted_rate"] == 0.5
    assert boss["median_first_reply_seconds"] == 210.0
    assert boss["outbound_service_messages_month"] == 2
    # Deals that entered "new": won (by its created event), N and P. One is won.
    assert boss["conversion_by_stage"]["new"] == pytest.approx(1 / 3, abs=1e-3)
    assert boss["conversion_by_stage"]["qualifying"] == 0
    assert boss["idle_days_by_stage"]["new"] >= 0
    mine = env["as_"](env["ben"]).sync("GET", "/api/metrics")[1]
    assert mine["proposals_accepted_rate"] is None  # Avery's deal is not Ben's to see
    assert mine["conversion_by_stage"]["new"] == 0


def test_attendant_without_a_deal_gets_the_conversation_back_when_giving_it_up(env):
    avery = env["as_"](env["avery"])
    _, conv = human_conversation(env)  # avery sees it only as attendant
    status, data = avery.sync("PUT", f"/api/conversations/{conv}/mode", {"mode": "agent"})
    assert status == 200
    assert (data["id"], data["mode"], data["assignee_id"]) == (conv, "agent", None)
    # from here on the usual rule applies again
    assert avery.sync("PUT", f"/api/conversations/{conv}/mode", {"mode": "human"})[0] == 404


def test_set_mode_answers_without_reading_the_conversation_again(monkeypatch):
    seen = {"id": 7, "mode": "human", "assignee_id": 1, "contact": {"id": 3}}
    writes = []
    conn = SimpleNamespace(transaction=nullcontext, execute=lambda *a: writes.append(a))
    monkeypatch.setattr(live, "lock_conversation", lambda *a: dict(seen))
    monkeypatch.setattr(live, "load_conversation", lambda *a: None)  # no longer visible
    user = SimpleNamespace(id=1, role="seller")
    answer = live.set_mode(7, live.ModeChange(mode="agent"), user, conn)
    assert answer == {**seen, "mode": "agent", "assignee_id": None}
    assert len(writes) == 1
