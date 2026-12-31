"""The runner has to hand the arrival conflict to the plan. No database, network or model.

run_once runs for real, with the real sweep, claim, lock check and fixed rule. Only the
connection, load_inbound and apply_plan are doubles. The job starts with an expired lock and
the chat is already back with the agent.
"""

from __future__ import annotations

from contextlib import nullcontext
from datetime import UTC, datetime, timedelta

import pytest

from app.rules import fixed_rule
from app.worker import runner
from app.worker.policy import CONFLICT_MARK, Plan, conflict_marked, keep_retry_note
from app.worker.store import CLAIM_SQL
from contracts.interfaces import AgentResult

BODIES = [
    "Parar!",
    "STOP",
    "quero falar com um atendente",
    "qual a garantia do painel?",
]
NOTES = [CONFLICT_MARK, keep_retry_note(CONFLICT_MARK, "earlier write failed")]


class Cursor:
    def __init__(self, rows: list[dict]) -> None:
        self.rows = rows

    def fetchone(self):
        return self.rows[0] if self.rows else None

    def fetchall(self):
        return self.rows


class Conn:
    """One job row. Any statement the test does not know fails loudly."""

    def __init__(self, note: str | None) -> None:
        self.job = {
            "id": 1,
            "kind": "process_inbound",
            "message_id": 10,
            "attempts": 1,
            "status": "running",
            "locked_at": datetime.now(UTC) - timedelta(minutes=5),
            "last_error": note,
        }
        self.resumed = False

    def transaction(self):
        return nullcontext()

    def execute(self, sql: str, params: tuple = ()):
        job = self.job
        text = " ".join(sql.split())
        if sql == CLAIM_SQL:
            if job["status"] != "queued":
                return Cursor([])
            job.update(status="running", attempts=job["attempts"] + 1, locked_at=datetime.now(UTC))
            return Cursor([dict(job)])
        if text.startswith("WITH stuck AS"):
            # Last-attempt and stuck-send sweeps: nothing here matches them.
            return Cursor([])
        if text.startswith("SELECT id, last_error FROM jobs"):
            stuck_after, max_attempts = params
            expired = (
                job["status"] == "running"
                and job["locked_at"] < datetime.now(UTC) - stuck_after
                and job["attempts"] < max_attempts
            )
            return Cursor([dict(job)] if expired else [])
        if text.startswith("UPDATE jobs SET status = 'queued', locked_at = NULL, run_after = clock_timestamp(),"):
            job.update(status="queued", locked_at=None, last_error=params[0])
            self.resumed = True
            return Cursor([])
        if text.startswith("SELECT 1 FROM jobs"):
            owned = job["status"] == "running" and job["locked_at"] == params[1]
            return Cursor([{"owned": 1}] if owned else [])
        if text.startswith("SELECT ct.id FROM messages"):
            return Cursor([{"id": 1}])
        raise AssertionError(f"unexpected statement: {text}")


class Agent:
    def __init__(self) -> None:
        self.calls = 0

    def answer(self, history, deal, search) -> AgentResult:
        self.calls += 1
        return AgentResult(intent="other", reply=None)


def run(monkeypatch, note: str | None, body: str):
    conn, agent, sender = Conn(note), Agent(), runner.LocalSender()
    applied: list[tuple[Plan, list, dict]] = []
    state = {
        "message_id": 10,
        "body": body,
        "direction": "in",
        "author": "customer",
        "conversation_id": 1,
        "contact_id": 1,
        "mode": "agent",
        "last_inbound_at": datetime.now(UTC),
        "opted_out": False,
        "messages": {},
        "stages": {},
        "open_deal": None,
        "history": [],
        "deal_view": None,
    }

    def apply_plan(connection, job, fresh, plan, sources, *, language=None):
        applied.append((plan, sources, job))
        connection.job.update(status="done", locked_at=None, last_error=None)

    monkeypatch.setattr(runner, "load_inbound", lambda connection, message_id: dict(state))
    monkeypatch.setattr(runner, "apply_plan", apply_plan)
    worked = runner.run_once(
        conn, agent=agent, search=object(), sender=sender, fixed_rule=fixed_rule
    )
    assert worked and conn.resumed, "the expired lock was not resumed and claimed"
    assert conn.job["status"] == "done", conn.job["last_error"]
    assert len(applied) == 1
    return applied[0], agent, sender


@pytest.mark.parametrize("note", NOTES, ids=["at-arrival", "after-a-retry"])
@pytest.mark.parametrize("body", BODIES)
def test_the_conflict_reaches_the_plan_after_an_expired_lock(monkeypatch, note, body):
    (plan, sources, job), agent, sender = run(monkeypatch, note, body)
    assert conflict_marked(job["last_error"])
    assert plan.set_opted_out is False
    assert plan.confirm_opt_out is False
    assert plan.release_notice is False
    assert plan.outbound is None
    assert plan.mode_human is True
    assert plan.create_deal is False and plan.proposals == () and plan.task is None
    assert sources == []
    assert sender.sent == []
    assert agent.calls == 0


def test_without_the_mark_the_same_harness_unsubscribes(monkeypatch):
    (plan, _, _), agent, _ = run(monkeypatch, None, "Parar!")
    assert plan.set_opted_out is True
    assert plan.outbound is not None
    assert agent.calls == 0


def test_without_the_mark_the_same_harness_calls_the_agent(monkeypatch):
    _, agent, _ = run(monkeypatch, None, "qual a garantia do painel?")
    assert agent.calls == 1
