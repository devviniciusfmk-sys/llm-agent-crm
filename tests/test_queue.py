from __future__ import annotations

import unittest
from contextlib import contextmanager
from typing import Any

from app.queue import enqueue, run_once


class FakeCursor:
    def __init__(self, db: FakeDB) -> None:
        self.db = db
        self._result: list[tuple[Any, ...]] = []

    def __enter__(self) -> FakeCursor:
        return self

    def __exit__(self, *args: Any) -> None:
        return None

    def execute(self, sql: str, params: tuple[Any, ...] = ()) -> None:
        self.db.queries.append((sql.strip(), params))
        normalized = " ".join(sql.split())

        if "INSERT INTO contacts" in normalized:
            name, phone = params
            if phone in self.db.contacts_by_phone:
                cid = self.db.contacts_by_phone[phone]
                self.db.contacts[cid]["name"] = name
            else:
                cid = self.db.next_id("contacts")
                self.db.contacts[cid] = {
                    "id": cid,
                    "name": name,
                    "phone": phone,
                    "opted_out_at": None,
                }
                self.db.contacts_by_phone[phone] = cid
            self._result = [(cid,)]

        elif "INSERT INTO conversations" in normalized:
            (contact_id,) = params
            if contact_id in self.db.conversations_by_contact:
                conv_id = self.db.conversations_by_contact[contact_id]
            else:
                conv_id = self.db.next_id("conversations")
                self.db.conversations[conv_id] = {
                    "id": conv_id,
                    "contact_id": contact_id,
                    "mode": "agent",
                }
                self.db.conversations_by_contact[contact_id] = conv_id
            self._result = [(conv_id,)]

        elif "INSERT INTO messages" in normalized and "'inbound'" in normalized:
            conv_id, provider_id, body = params
            if provider_id in self.db.messages_by_provider:
                self._result = []
            else:
                mid = self.db.next_id("messages")
                self.db.messages[mid] = {
                    "id": mid,
                    "conversation_id": conv_id,
                    "provider_message_id": provider_id,
                    "reply_to_id": None,
                    "direction": "inbound",
                    "body": body,
                    "delivery_status": "delivered",
                }
                self.db.messages_by_provider[provider_id] = mid
                self._result = [(mid,)]

        elif "INSERT INTO jobs" in normalized:
            message_id, payload = params
            if message_id in self.db.jobs_by_message:
                self._result = []
            else:
                jid = self.db.next_id("jobs")
                self.db.jobs[jid] = {
                    "id": jid,
                    "message_id": message_id,
                    "payload": payload,
                    "status": "pending",
                    "attempts": 0,
                    "max_attempts": 5,
                    "last_error": None,
                }
                self.db.jobs_by_message[message_id] = jid
                self._result = [(jid,)]

        elif "FROM jobs j" in normalized and "FOR UPDATE OF j SKIP LOCKED" in normalized:
            ready = []
            for jid in sorted(self.db.jobs):
                job = self.db.jobs[jid]
                if job["status"] != "pending":
                    continue
                msg = self.db.messages[job["message_id"]]
                conv = self.db.conversations[msg["conversation_id"]]
                contact = self.db.contacts[conv["contact_id"]]
                has_earlier = any(
                    other["id"] < jid
                    and other["status"] in ("pending", "processing")
                    and self.db.conversations[
                        self.db.messages[other["message_id"]]["conversation_id"]
                    ]["contact_id"]
                    == contact["id"]
                    for other in self.db.jobs.values()
                )
                if not has_earlier:
                    ready.append(
                        (
                            jid,
                            job["message_id"],
                            conv["id"],
                            msg["body"],
                            contact["id"],
                            contact["name"],
                            contact["opted_out_at"] is not None,
                            conv["mode"],
                        )
                    )
                    break
            self._result = ready

        elif "UPDATE jobs SET status = 'processing'" in normalized:
            (jid,) = params
            self.db.jobs[jid]["status"] = "processing"
            self._result = []

        elif "UPDATE contacts SET opted_out_at" in normalized:
            (cid,) = params
            self.db.contacts[cid]["opted_out_at"] = "now"
            self._result = []

        elif "UPDATE conversations SET mode = 'human'" in normalized:
            (conv_id,) = params
            self.db.conversations[conv_id]["mode"] = "human"
            self._result = []

        elif "INSERT INTO messages" in normalized and "'outbound'" in normalized:
            conv_id, reply_to_id, body = params
            if reply_to_id in self.db.outbound_by_reply_to:
                self._result = []
            else:
                mid = self.db.next_id("messages")
                self.db.messages[mid] = {
                    "id": mid,
                    "conversation_id": conv_id,
                    "provider_message_id": None,
                    "reply_to_id": reply_to_id,
                    "direction": "outbound",
                    "body": body,
                    "delivery_status": "pending",
                }
                self.db.outbound_by_reply_to[reply_to_id] = mid
                self._result = [(mid,)]

        elif "UPDATE jobs SET status = 'done'" in normalized:
            (jid,) = params
            self.db.jobs[jid]["status"] = "done"
            self._result = []

        elif "UPDATE jobs SET attempts = attempts + 1" in normalized:
            last_error, jid = params
            job = self.db.jobs[jid]
            job["attempts"] += 1
            job["status"] = "failed" if job["attempts"] >= job["max_attempts"] else "pending"
            job["last_error"] = last_error
            self._result = []

        else:
            self._result = []

    def fetchone(self) -> tuple[Any, ...] | None:
        return self._result[0] if self._result else None


class FakeDB:
    def __init__(self) -> None:
        self._seq: dict[str, int] = {}
        self.contacts: dict[int, dict[str, Any]] = {}
        self.contacts_by_phone: dict[str, int] = {}
        self.conversations: dict[int, dict[str, Any]] = {}
        self.conversations_by_contact: dict[int, int] = {}
        self.messages: dict[int, dict[str, Any]] = {}
        self.messages_by_provider: dict[str, int] = {}
        self.outbound_by_reply_to: dict[int, int] = {}
        self.jobs: dict[int, dict[str, Any]] = {}
        self.jobs_by_message: dict[int, int] = {}
        self.queries: list[tuple[str, tuple[Any, ...]]] = []
        self.tx_depth = 0

    def next_id(self, table: str) -> int:
        self._seq[table] = self._seq.get(table, 0) + 1
        return self._seq[table]

    def cursor(self) -> FakeCursor:
        return FakeCursor(self)

    @contextmanager
    def transaction(self) -> Any:
        self.tx_depth += 1
        try:
            yield
        finally:
            self.tx_depth -= 1


class QueueTests(unittest.TestCase):
    def test_enqueue_batch_is_transactional_and_idempotent(self) -> None:
        db = FakeDB()
        count = enqueue(
            [
                {"provider_id": "wamid-1", "phone": "+5511999990001", "name": "Ana", "text": "Oi"},
                {"provider_id": "wamid-1", "phone": "+5511999990001", "name": "Ana", "text": "Oi"},
                {"provider_id": "wamid-2", "phone": "+5511999990001", "name": "Ana", "text": "Quero saber"},
            ],
            conn=db,
        )
        self.assertEqual(count, 2)
        self.assertEqual(len(db.contacts), 1)
        self.assertEqual(len(db.conversations), 1)
        self.assertEqual(len(db.messages), 2)
        self.assertEqual(len(db.jobs), 2)

    def test_run_once_empty_returns_false(self) -> None:
        db = FakeDB()
        self.assertFalse(run_once(conn=db))

    def test_run_once_persists_reply_opt_out_and_human_mode(self) -> None:
        db = FakeDB()
        enqueue(
            [{"provider_id": "wamid-10", "phone": "+5511999990002", "name": "Bia", "text": "sair"}],
            conn=db,
        )

        def fake_decide(*, message: str, name: str, opted_out: bool, mode: str) -> dict[str, Any]:
            self.assertEqual(message, "sair")
            self.assertEqual(name, "Bia")
            self.assertFalse(opted_out)
            self.assertEqual(mode, "agent")
            return {"intent": "opt_out", "reply": "Tudo bem, removemos seu contato.", "escalate": True}

        self.assertTrue(run_once(conn=db, decide_fn=fake_decide))
        self.assertEqual(db.jobs[1]["status"], "done")
        self.assertIsNotNone(db.contacts[1]["opted_out_at"])
        self.assertEqual(db.conversations[1]["mode"], "human")
        outbound = [m for m in db.messages.values() if m["direction"] == "outbound"]
        self.assertEqual(len(outbound), 1)
        self.assertEqual(outbound[0]["reply_to_id"], 1)
        self.assertEqual(outbound[0]["delivery_status"], "pending")

    def test_run_once_failure_keeps_message_recoverable(self) -> None:
        db = FakeDB()
        enqueue(
            [{"provider_id": "wamid-20", "phone": "+5511999990003", "name": "Leo", "text": "ola"}],
            conn=db,
        )

        def failing_decide(**kwargs: Any) -> dict[str, Any]:
            raise RuntimeError("llm timeout")

        self.assertTrue(run_once(conn=db, decide_fn=failing_decide))
        self.assertEqual(db.jobs[1]["status"], "pending")
        self.assertEqual(db.jobs[1]["attempts"], 1)
        self.assertEqual(db.jobs[1]["last_error"], "llm timeout")
        outbound = [m for m in db.messages.values() if m["direction"] == "outbound"]
        self.assertEqual(len(outbound), 0)


if __name__ == "__main__":
    unittest.main()
