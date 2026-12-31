"""An answer outside the schema calls a person at once and sends one fixed notice.

GraphAgent, run_once, apply_plan and the send step run for real. The model, the search and the
connection are doubles: the connection keeps one chat, its messages and its job queue in memory.
Quota and timeout keep the other flow: three attempts and silence. No database or network.
"""

from __future__ import annotations

import json
from contextlib import nullcontext
from datetime import UTC, datetime, timedelta

import pytest

from app.agent.graph import GraphAgent
from app.rules import fixed_rule
from app.worker import runner
from app.worker.policy import MessageSnap
from app.worker.store import CLAIM_SQL
from contracts.interfaces import AgentUnavailable, Turn
from tests.worker.test_conflict_wiring import Cursor

LANGUAGES = ["pt", "es", "en"]
QUESTION = {
    "pt": "quero revisar o telhado",
    "es": "Necesito revisar el techo",
    "en": "Please review the roof",
}
NOTICE = {
    "pt": "Uma pessoa da equipe vai atender.",
    "es": "Una persona del equipo va a atender.",
    "en": "Someone from the team will take care of this.",
}
MARKER = "INVALID-TEXT"
# The model's own language is wrong on purpose: the notice follows the customer.
INVALID = {
    "not-json": f"{MARKER} not json",
    "greeting": json.dumps({"intent": "greeting", "language": "en", "reply": MARKER}),
    "truncated": '{"intent": "other", "reply": "' + MARKER,
    "no-intent": json.dumps({"reply": MARKER}),
    "wrong-type": json.dumps({"intent": "other", "reply": MARKER, "handoff": "yes"}),
    "unknown-language": json.dumps({"intent": "other", "language": "fr", "reply": MARKER}),
    "fenced-greeting": '```json\n{"intent":"greeting","reply":"INVALID-TEXT"}\n```',
    "fenced-bad-type": '```\n{"intent":"other","handoff":"false"}\n```',
    "fenced-truncated": '```json\n{"intent":"other"\n```',
}


class Db:
    """One chat and its queue. A statement it does not know is recorded and fails the test."""

    def __init__(self, language: str, *, current: str | None = None, before=(), after=()) -> None:
        """before and after are (author, body) rows already in the chat, around the current one."""
        self.mode = "agent"
        self.last_inbound_at = datetime.now(UTC)
        self.opted_out_at = None
        self.messages: list[dict] = []
        self.jobs: list[dict] = []
        self.unknown: list[str] = []
        self.clock = 0
        for author, body in before:
            self._history(author, body)
        self.receive(current or QUESTION[language])
        for author, body in after:
            self._history(author, body)

    def _history(self, author: str, body: str) -> None:
        direction = "in" if author == "customer" else "out"
        self._message(body, direction, author, "history")

    def receive(self, body: str) -> None:
        message = self._message(body, "in", "customer", "received")
        self._job("process_inbound", message["id"], None)

    def _message(self, body: str, direction: str, author: str, status: str) -> dict:
        row = {
            "id": len(self.messages) + 10,
            "body": body,
            "direction": direction,
            "author": author,
            "status": status,
        }
        self.messages.append(row)
        return row

    def _job(self, kind: str, message_id: int, note: str | None) -> None:
        self.jobs.append(
            {
                "id": len(self.jobs) + 1,
                "kind": kind,
                "message_id": message_id,
                "attempts": 0,
                "status": "queued",
                "locked_at": None,
                "last_error": note,
            }
        )

    def message(self, message_id: int) -> dict:
        return next(m for m in self.messages if m["id"] == message_id)

    def outbound(self) -> list[dict]:
        return [m for m in self.messages if m["direction"] == "out" and m["status"] != "history"]

    def transaction(self):
        return nullcontext()

    def load_inbound(self, _conn, message_id: int) -> dict:
        message = self.message(message_id)
        return {
            "message_id": message_id,
            "body": message["body"],
            "direction": message["direction"],
            "author": message["author"],
            "conversation_id": 1,
            "contact_id": 1,
            "mode": self.mode,
            "last_inbound_at": self.last_inbound_at,
            "opted_out": self.opted_out_at is not None,
            "messages": {
                m["id"]: MessageSnap(m["id"], 1, m["direction"], m["author"], m["body"])
                for m in self.messages
            },
            "stages": {},
            "open_deal": None,
            "history": [Turn(m["id"], m["author"], m["body"]) for m in self.messages],
            "deal_view": None,
        }

    def load_send(self, _conn, message_id: int) -> dict:
        message = self.message(message_id)
        return {
            "message_id": message_id,
            "body": message["body"],
            "author": message["author"],
            "status": message["status"],
            "conversation_id": 1,
            "mode": self.mode,
            "last_inbound_at": self.last_inbound_at,
            "opted_out_at": self.opted_out_at,
            "phone": "+5511999990001",
            "wa_user_id": None,
        }

    def execute(self, sql: str, params: tuple = ()):
        text = " ".join(sql.split())
        if sql == CLAIM_SQL:
            job = next((j for j in self.jobs if j["status"] == "queued"), None)
            if job is None:
                return Cursor([])
            self.clock += 1
            job.update(status="running", attempts=job["attempts"] + 1, locked_at=self.clock)
            return Cursor([dict(job)])
        if text.startswith(("WITH stuck AS", "SELECT id, last_error FROM jobs")):
            return Cursor([])
        if text.startswith("SELECT 1 FROM jobs"):
            owned = [j for j in self.jobs if j["id"] == params[0] and j["status"] == "running"]
            return Cursor([{"owned": 1}] if owned else [])
        if text.startswith("SELECT ct.id FROM messages"):
            return Cursor([{"id": 1}])
        if text.startswith("SELECT conversation_id FROM messages"):
            return Cursor([{"conversation_id": 1}])
        if text.startswith("SELECT clock_timestamp()"):
            return Cursor([{"now": datetime.now(UTC)}])
        if "FROM kb_chunks" in text or "FROM deals" in text:
            return Cursor([])
        if text.startswith("UPDATE conversations SET mode = 'human'"):
            self.mode = "human"
            return Cursor([])
        if text.startswith("INSERT INTO messages"):
            return Cursor([self._message(params[1], "out", "agent", "queued")])
        if text.startswith("INSERT INTO jobs"):
            self._job("send_message", params[0], params[1])
            return Cursor([])
        if text.startswith("UPDATE messages SET status = 'sent'"):
            self.message(params[0])["status"] = "sent"
            return Cursor([])
        if text.startswith("UPDATE messages SET status = 'failed'"):
            self.message(params[0])["status"] = "failed"
            return Cursor([])
        if text.startswith("UPDATE jobs SET status = "):
            status = text.split("'")[1]
            job_id = params[-2]
            job = next(j for j in self.jobs if j["id"] == job_id)
            job.update(status=status, locked_at=None, last_error=params[-3])
            done = Cursor([])
            done.rowcount = 1
            return done
        self.unknown.append(text)
        raise AssertionError(f"unexpected statement: {text}")


class Search:
    def find(self, question: str, *, limit: int = 5):
        return []


class Model:
    def __init__(self, answer, during=None) -> None:
        self.answer = answer
        self.during = during
        self.calls = 0

    def complete(self, messages):
        self.calls += 1
        if self.during:
            self.during()
        if isinstance(self.answer, Exception):
            raise self.answer
        return self.answer


def worker(monkeypatch, db: Db, model: Model):
    monkeypatch.setattr(runner, "load_inbound", db.load_inbound)
    monkeypatch.setattr(runner, "load_send", db.load_send)
    agent, sender = GraphAgent(model), runner.LocalSender()

    def step() -> bool:
        worked = runner.run_once(
            db, agent=agent, search=Search(), sender=sender, fixed_rule=fixed_rule
        )
        assert db.unknown == []
        return worked

    def drain() -> None:
        for _ in range(12):
            if not step():
                return
        raise AssertionError("the queue did not empty")

    return step, drain, sender


@pytest.mark.parametrize("kind", INVALID)
@pytest.mark.parametrize("language", LANGUAGES)
def test_invalid_output_calls_a_person_and_sends_one_notice(monkeypatch, language, kind):
    db, model = Db(language), Model(INVALID[kind])
    step, drain, sender = worker(monkeypatch, db, model)

    assert step()
    # At once: no retry, the chat already belongs to a person, one notice is waiting.
    assert db.jobs[0]["status"] == "done"
    assert db.mode == "human"
    assert [m["body"] for m in db.outbound()] == [NOTICE[language]]

    drain()
    assert [item["body"] for item in sender.sent] == [NOTICE[language]]
    assert [m["status"] for m in db.outbound()] == ["sent"]

    db.receive(QUESTION[language])
    drain()
    assert model.calls == 1
    assert len(sender.sent) == 1 and len(db.outbound()) == 1


@pytest.mark.parametrize("change", ["human", "opt-out"])
@pytest.mark.parametrize("kind", ["not-json", "greeting"])
@pytest.mark.parametrize("language", LANGUAGES)
def test_no_notice_if_the_chat_changed_while_the_model_ran(monkeypatch, language, kind, change):
    db = Db(language)

    def during() -> None:
        if change == "human":
            db.mode = "human"
        else:
            db.opted_out_at = datetime.now(UTC)

    model = Model(INVALID[kind], during)
    _step, drain, sender = worker(monkeypatch, db, model)
    drain()
    assert model.calls == 1
    assert db.outbound() == [] and sender.sent == []
    assert [j["status"] for j in db.jobs] == ["done"]


@pytest.mark.parametrize("failure", ["quota", "timeout"])
@pytest.mark.parametrize("language", LANGUAGES)
def test_quota_and_timeout_try_three_times_and_stay_silent(monkeypatch, language, failure):
    error = TimeoutError() if failure == "timeout" else AgentUnavailable("quota")
    db, model = Db(language), Model(error)
    step, drain, sender = worker(monkeypatch, db, model)

    assert step()
    assert db.jobs[0]["status"] == "queued" and db.mode == "agent"
    drain()
    assert model.calls == 3
    assert db.mode == "human"
    assert db.outbound() == [] and sender.sent == []


def notice_for(monkeypatch, db: Db) -> list[str]:
    """Runs the chat with an invalid answer that claims English, and returns what was sent."""
    model = Model(INVALID["greeting"])
    _step, drain, sender = worker(monkeypatch, db, model)
    drain()
    assert model.calls == 1
    assert db.mode == "human"
    return [item["body"] for item in sender.sent]


CLEAR = [
    # reported by the A+B review as answered in Portuguese
    ("es", "Aceptan tarjeta de crédito?"),
    ("es", "Pueden venir mañana por la tarde?"),
    ("en", "Do you accept credit cards?"),
    ("en", "Water drips every time it rains"),
    # Portuguese controls
    ("pt", "Vocês aceitam cartão de crédito?"),
    ("pt", "Podem vir amanhã à tarde?"),
    ("pt", "A água pinga toda vez que chove"),
    # further cases
    ("es", "Cuánto cuesta la instalación?"),
    ("es", "Se moja la sala cuando llueve"),
    ("en", "How much does the installation cost?"),
    ("en", "My ceiling is leaking"),
    ("pt", "Quanto custa a instalação?"),
    ("pt", "Vale a pena?"),
    ("pt", "Será que vale?"),
    ("pt", "Teve queda de energia"),
    ("pt", "Já foi pago"),
    ("es", "Ya fue hecho el pago"),
    ("es", "Cuánto tiempo queda para la instalación?"),
]


@pytest.mark.parametrize(("language", "body"), CLEAR)
def test_notice_follows_the_language_of_a_clear_message(monkeypatch, language, body):
    db = Db(language, current=body)
    assert notice_for(monkeypatch, db) == [NOTICE[language]]


AMBIGUOUS = ["ok", "OK!", "2", "1500"]
OTHER = {"pt": "es", "es": "en", "en": "es"}


@pytest.mark.parametrize("current", AMBIGUOUS)
@pytest.mark.parametrize("language", LANGUAGES)
def test_ambiguous_reply_uses_the_earlier_customer_turn(monkeypatch, language, current):
    other = QUESTION[OTHER[language]]
    db = Db(
        language,
        current=current,
        before=[("customer", QUESTION[language]), ("agent", other), ("user", other)],
        after=[("customer", other)],
    )
    assert notice_for(monkeypatch, db) == [NOTICE[language]]


@pytest.mark.parametrize("language", LANGUAGES)
def test_an_earlier_ambiguous_turn_is_passed_over(monkeypatch, language):
    before = [("customer", QUESTION[language]), ("customer", "ok")]
    db = Db(language, current="2", before=before)
    assert notice_for(monkeypatch, db) == [NOTICE[language]]


@pytest.mark.parametrize("current", ["ok", "2"])
@pytest.mark.parametrize("language", ["es", "en"])
def test_without_an_earlier_customer_turn_others_do_not_set_the_language(
    monkeypatch, language, current
):
    """Model, seller and later turns are ignored, so the default Portuguese stays."""
    text = QUESTION[language]
    db = Db(
        "pt",
        current=current,
        before=[("agent", text), ("user", text)],
        after=[("customer", text)],
    )
    assert notice_for(monkeypatch, db) == [NOTICE["pt"]]


@pytest.mark.parametrize(("language", "earlier"), [("pt", "es"), ("es", "en"), ("en", "pt")])
def test_clear_current_language_beats_the_history(monkeypatch, language, earlier):
    db = Db(language, before=[("customer", QUESTION[earlier])])
    assert notice_for(monkeypatch, db) == [NOTICE[language]]


@pytest.mark.parametrize("change", ["opt-out", "window-closed"])
@pytest.mark.parametrize("language", LANGUAGES)
def test_queued_notice_is_not_sent_after_opt_out_or_closed_window(monkeypatch, language, change):
    db = Db(language)
    step, drain, sender = worker(monkeypatch, db, Model(INVALID["not-json"]))
    assert step()
    assert [m["status"] for m in db.outbound()] == ["queued"]
    if change == "opt-out":
        db.opted_out_at = datetime.now(UTC)
    else:
        db.last_inbound_at = datetime.now(UTC) - timedelta(hours=25)
    drain()
    assert sender.sent == []
    assert [m["status"] for m in db.outbound()] == ["failed"]
    assert db.mode == "human"


@pytest.mark.parametrize("current", ["vale", "será", "saber", "visitar", "enviar", "queda", "pago"])
@pytest.mark.parametrize("language", LANGUAGES)
def test_shared_words_do_not_override_the_customer_language(monkeypatch, current, language):
    db = Db(language, current=current, before=[("customer", QUESTION[language])])
    assert notice_for(monkeypatch, db) == [NOTICE[language]]


def test_invalid_output_logs_only_job_id_and_reason(monkeypatch, caplog):
    db = Db("pt", current="minha conta privada 98765")
    with caplog.at_level("WARNING", logger="app.worker"):
        assert notice_for(monkeypatch, db) == [NOTICE["pt"]]
    assert [r.getMessage() for r in caplog.records if r.name == "app.worker"] == [
        f"job {db.jobs[0]['id']}: invalid model output, requesting human handoff"
    ]
    assert MARKER not in caplog.text
    assert "98765" not in caplog.text
