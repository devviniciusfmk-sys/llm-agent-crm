"""Public fields and approval history over an in-memory mock transport."""

from __future__ import annotations

import copy
import json

import httpx
import pytest

from . import walkthrough as rec

PASSWORD, TOKEN, CSRF = "pw-for-test", "session-for-test", "csrf-for-test"
PROPOSAL_STAGE, QUALIFYING = 3, 2
AT = "2026-01-01T00:00:00Z"


class StandIn:
    def __init__(self) -> None:
        self.reset()
        self.contact_name = rec.SCRIPT_NAME
        self.card_title = "Farm solar"
        self.fake_parts: list[str] = []
        self.writes: list[str] = []

    def reset(self) -> None:
        self.stage, self.messages, self.proposals = QUALIFYING, [], []
        self.events = [self.event(1, "created", None, {"stage_id": QUALIFYING})]

    def event(self, id, action, before, after, proposal_id=None, undoes=None) -> dict:
        return {
            "id": id, "actor": "user", "user_name": "Morgan Ellis", "action": action,
            "before": before, "after": after, "proposal_id": proposal_id,
            "undoes_event_id": undoes, "can_undo": True, "created_at": AT,
        }

    def deal(self) -> dict:
        return {
            "id": 1, "title": self.card_title, "value_cents": 100, "currency": "USD",
            "stage_id": self.stage, "version": len(self.events), "stage_entered_at": AT,
            "owner_id": 2, "conversation_id": 7 if self.messages else None,
            "pending_proposals": sum(p["status"] == "pending" for p in self.proposals),
            "next_task_due_at": None, "internal_note": "never kept",
            "contact": {"id": 1, "name": self.contact_name, "phone": rec.SCRIPT_PHONE,
                        "opted_out": False},
        }

    def say(self, author, body, sources=()) -> None:
        self.messages.append({
            "id": len(self.messages) + 1, "direction": "in" if author == "customer" else "out",
            "author": author, "body": body, "sources": list(sources), "created_at": AT,
            "status": "received" if author == "customer" else "sent",
        })

    def __call__(self, request: httpx.Request) -> httpx.Response:
        path, method = request.url.path, request.method
        if method != "GET":
            self.writes.append(path)
        if path == "/health":
            return httpx.Response(200, json={"status": "ok", "fake_parts": self.fake_parts})
        if path == "/api/login":
            return httpx.Response(
                200, json={"csrf_token": CSRF, "recorded_replies": True},
                headers={"set-cookie": f"crm_session={TOKEN}; Secure; HttpOnly; Path=/"},
            )
        assert request.headers["Cookie"] == f"crm_session={TOKEN}"
        if method != "GET" and path.startswith("/api/"):
            assert request.headers["X-CSRF-Token"] == CSRF
        if path == "/simulator/messages":
            body = json.loads(request.content)["body"]
            self.say("customer", body)
            if body == rec.QUESTION:
                source = {"chunk_id": 9, "document_title": "Warranty (DEMO)", "quote": "25 years"}
                self.say("agent", "25 years", [source])
            else:
                self.proposals.append({
                    "id": 5, "action": "move_stage", "status": "pending", "created_at": AT,
                    "before": {"stage_id": QUALIFYING}, "after": {"stage_id": PROPOSAL_STAGE},
                    "evidence": {"message_id": len(self.messages), "quote": body, "body": body},
                })
            return httpx.Response(202, json={"stored": 1})
        if path == "/api/proposals/5/approve":
            self.proposals[0]["status"] = "approved"
            self.stage = PROPOSAL_STAGE
            self.events.append(self.event(
                2, "move_stage", {"stage_id": QUALIFYING}, {"stage_id": PROPOSAL_STAGE}, 5))
            return httpx.Response(200, json=self.deal())
        if path == "/api/events/2/undo":
            self.stage = QUALIFYING
            self.events.append(self.event(
                3, "move_stage", {"stage_id": PROPOSAL_STAGE}, {"stage_id": QUALIFYING},
                undoes=2))
            return httpx.Response(200, json=self.deal())
        chat = {
            "id": 7, "mode": "agent", "assignee_id": None, "window_open_until": None,
            "contact": self.deal()["contact"],
            "last_message": self.messages[-1] if self.messages else None,
        }
        answers = {
            "/api/board": {
                "stages": [{"id": self.stage, "key": "k", "name": "n", "kind": "open",
                            "total_cents": 100, "deals": [self.deal()]}],
                "users": [{"id": 2, "name": "Avery Reed", "role": "seller",
                           "email": "never@kept.test"}],
            },
            "/api/conversations": [chat] if self.messages else [],
            "/api/conversations/7/messages": self.messages,
            "/api/proposals": [
                {**p, "deal": self.deal()} for p in self.proposals if p["status"] == "pending"
            ],
            "/api/deals/1": {"deal": self.deal(), "events": self.events, "tasks": []},
            "/openapi.json": {"info": {"version": "1.1.0"}},
        }
        return httpx.Response(200, json=answers[path])


def run(stand_in: StandIn, reset=None) -> dict:
    api = rec.Api(stand_in)
    with api.http:
        assert api.sign_in(PASSWORD)
        steps = rec.walkthrough(api, reset)
        fixture = {
            "format": rec.FORMAT,
            "version": rec.VERSION,
            "steps": steps,
            "provenance": {
                "origin": str(api.http.base_url),
                "restart": "observed" if reset else "replay",
                "payload_sha256": rec.digest(steps),
            },
        }
        rec.verify(fixture)
        return fixture


@pytest.mark.parametrize("observed", [False, True])
def test_the_walkthrough_is_recorded_with_public_fields_only(observed: bool) -> None:
    stand_in = StandIn()
    recording = run(stand_in, stand_in.reset if observed else None)
    assert [s["id"] for s in recording["steps"]] == list(rec.STEPS)
    assert recording["provenance"]["restart"] == ("observed" if observed else "replay")
    text = json.dumps(recording)
    for hidden in (PASSWORD, TOKEN, CSRF, "never kept", "never@kept.test", "crm_session"):
        assert hidden not in text
    rec.verify(recording)


@pytest.mark.parametrize(
    "url",
    ["https://crm.example.com", "http://127.0.0.1.example.com", "http://a:b@127.0.0.1",
     "http://127.0.0.1:8000/x", "file:///tmp/x", "http://0.0.0.0:8000"],
)
def test_only_a_local_origin_is_accepted(url: str) -> None:
    with pytest.raises(rec.Refused):
        rec.local_origin(url)


@pytest.mark.parametrize("problem", ["real name", "stand-in parts", "used seed"])
def test_nothing_is_written_to_an_api_that_is_not_the_fresh_demo(problem: str) -> None:
    stand_in = StandIn()
    if problem == "real name":
        stand_in.contact_name = "Somebody Else"
    elif problem == "stand-in parts":
        stand_in.fake_parts = ["agent"]
    else:
        stand_in.say("customer", "earlier")
    with pytest.raises(rec.Refused):
        run(stand_in)
    assert [path for path in stand_in.writes if path != "/api/login"] == []


def test_a_title_outside_the_seed_is_refused() -> None:
    stand_in = StandIn()
    stand_in.card_title = "Real contract"
    with pytest.raises(rec.Refused, match="a card is not from the DEMO seed"):
        run(stand_in)
    assert [path for path in stand_in.writes if path != "/api/login"] == []


def test_a_changed_fixture_does_not_verify() -> None:
    recording = run(StandIn())
    edited = copy.deepcopy(recording)
    edited["steps"][2]["state"]["messages"][-1]["body"] = "typed by hand"
    with pytest.raises(rec.Refused, match="payload_sha256"):
        rec.verify(edited)
    edited = copy.deepcopy(recording)
    edited["steps"][0]["state"]["board"]["users"][0]["email"] = "x@y.test"
    edited["provenance"]["payload_sha256"] = rec.digest(edited["steps"])
    with pytest.raises(rec.Refused, match="board fields"):
        rec.verify(edited)
