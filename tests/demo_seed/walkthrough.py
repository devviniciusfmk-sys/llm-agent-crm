"""In-memory, mock-only contract checks for the original eight-step walkthrough."""

from __future__ import annotations

import hashlib
import json
from collections.abc import Callable
from typing import Any

import httpx

from demo.seed.smoke import QUESTION, REQUEST, Refused, local_origin
from demo.seed.workspace import (
    PHONES,
    SCRIPT_NAME,
    SCRIPT_PHONE,
    USERS,
    seeded_card_titles,
    seeded_person_names,
)

FORMAT = "crm-demo-recording"
VERSION = 1
STEPS = (
    "initial",
    "ready_message",
    "sourced_reply",
    "suggestion",
    "approval",
    "stage_changed",
    "undo",
    "restart",
)
SENT = {"sent", "delivered", "read"}


def pick(row: dict, names: str, **nested: Callable[[Any], Any]) -> dict:
    """Require every listed field and drop extra fields."""
    out = {name: row[name] for name in names.split()}
    for name, shape in nested.items():
        out[name] = None if row[name] is None else shape(row[name])
    return out


def many(shape: Callable[[Any], Any]) -> Callable[[list], list]:
    return lambda rows: [shape(row) for row in rows]


def demo_name(name: str) -> None:
    if name not in seeded_person_names():
        raise Refused("refused: a name is not from the DEMO seed")


def contact(row: dict) -> dict:
    demo_name(row["name"])
    if row["phone"] not in PHONES.values():
        raise Refused("refused: a phone is not from the DEMO seed")
    return pick(row, "id name phone opted_out")


def user(row: dict) -> dict:
    demo_name(row["name"])
    return pick(row, "id name role")


def deal(row: dict) -> dict:
    if row["title"] not in seeded_card_titles():
        raise Refused("refused: a card is not from the DEMO seed")
    return pick(
        row,
        "id title value_cents currency stage_id version stage_entered_at owner_id "
        "conversation_id pending_proposals next_task_due_at",
        contact=contact,
    )


def source(row: dict) -> dict:
    return pick(row, "chunk_id document_title quote")


def message(row: dict) -> dict:
    return pick(row, "id direction author body status created_at", sources=many(source))


def conversation(row: dict) -> dict:
    return pick(
        row,
        "id mode assignee_id window_open_until",
        contact=contact,
        last_message=message,
    )


def change(row: dict) -> dict:
    """before/after of an event or proposal: the fields of a card, nothing else."""
    known = "stage_id stage_entered_at position value_cents owner_id title".split()
    return {name: row[name] for name in known if name in row}


def event(row: dict) -> dict:
    if row.get("user_name"):
        demo_name(row["user_name"])
    return pick(
        row,
        "id actor user_name action proposal_id undoes_event_id can_undo created_at",
        before=change,
        after=change,
    )


def task(row: dict) -> dict:
    return pick(row, "id deal_id title due_at done_at created_by")


def proposal(row: dict) -> dict:
    return pick(
        row,
        "id action status created_at",
        deal=deal,
        before=change,
        after=change,
        evidence=lambda e: pick(e, "message_id quote body"),
    )


def stage(row: dict) -> dict:
    return pick(row, "id key name kind total_cents", deals=many(deal))


def board(row: dict) -> dict:
    return pick(row, "", stages=many(stage), users=many(user))


def detail(row: dict) -> dict:
    return pick(row, "", deal=deal, events=many(event), tasks=many(task))


# ---- the API -------------------------------------------------------------------------------


class Api:
    def __init__(self, stand_in: Callable) -> None:
        self.http = httpx.Client(
            base_url="http://127.0.0.1:8000", transport=httpx.MockTransport(stand_in)
        )

    def call(self, method: str, path: str, **kwargs: Any) -> Any:
        response = self.http.request(method, path, **kwargs)
        if not response.is_success:
            # The body is not printed: it may echo what was sent.
            raise Refused(f"refused: {method} {path} answered {response.status_code}")
        return response.json() if response.content else None

    def get(self, path: str) -> Any:
        return self.call("GET", path)

    def wait(self, what: str, check: Callable[[], Any]) -> None:
        if not check():
            raise Refused(f"missing mock response for {what}")

    def sign_in(self, password: str) -> bool:
        """Returns recorded_replies. The session stays in the client and is never stored."""
        manager = next(email for email, _, role in USERS if role == "manager")
        response = self.http.post("/api/login", json={"email": manager, "password": password})
        token = response.cookies.get("crm_session")
        if not response.is_success or not token:
            raise Refused(f"refused: sign-in answered {response.status_code}")
        body = response.json()
        # The cookie is Secure, so the client would not send it back over plain HTTP by itself.
        self.http.cookies.clear()
        self.http.headers["Cookie"] = f"crm_session={token}"
        self.http.headers["X-CSRF-Token"] = body["csrf_token"]
        return bool(body["recorded_replies"])

    def script_deal(self) -> dict:
        columns = self.get("/api/board")["stages"]
        found = [
            d for column in columns for d in column["deals"] if d["contact"]["phone"] == SCRIPT_PHONE
        ]
        if len(found) != 1:
            raise Refused("refused: the DEMO walkthrough card is not there exactly once")
        return found[0]

    def state(self) -> dict:
        current = self.script_deal()
        chat_id = current["conversation_id"]
        chats = many(conversation)(self.get("/api/conversations"))
        return {
            "board": board(self.get("/api/board")),
            "conversations": chats,
            "conversation": next((c for c in chats if c["id"] == chat_id), None),
            "messages": []
            if chat_id is None
            else many(message)(self.get(f"/api/conversations/{chat_id}/messages")),
            "proposals": [
                proposal(p)
                for p in self.get("/api/proposals")
                if p["deal"]["id"] == current["id"]
            ],
            "deal": detail(self.get(f"/api/deals/{current['id']}")),
        }

    def fresh(self) -> bool:
        """The walkthrough has not started: a new seed, or a reset one."""
        current = self.script_deal()
        events = self.get(f"/api/deals/{current['id']}")["events"]
        return (
            current["conversation_id"] is None
            and current["pending_proposals"] == 0
            and [e["action"] for e in events] == ["created"]
        )


def _step(name: str, state: dict, action: tuple | None = None, response: Any = None) -> dict:
    sent = None if action is None else dict(zip(("method", "path", "body"), action, strict=True))
    return {"id": name, "action": sent, "response": response, "state": state}


def walkthrough(api: Api, reset: Callable[[], None] | None = None) -> list[dict]:
    if api.get("/health").get("fake_parts") != []:
        raise Refused("refused: the API is running with stand-in parts")
    if not api.fresh():
        raise Refused("refused: the DEMO is not fresh; reset the seed first")
    initial = api.state()
    steps = [_step("initial", initial)]

    def say(text: str) -> tuple[tuple, dict]:
        body = {"phone": SCRIPT_PHONE, "name": SCRIPT_NAME, "body": text}
        answer = api.call("POST", "/simulator/messages", json=body)
        return ("POST", "/simulator/messages", body), pick(answer, "stored")

    def messages() -> list[dict]:
        chat_id = api.script_deal()["conversation_id"]
        return [] if chat_id is None else api.get(f"/api/conversations/{chat_id}/messages")

    action, answer = say(QUESTION)
    api.wait("the message", messages)
    steps.append(_step("ready_message", api.state(), action, answer))

    api.wait(
        "a sent reply with a source",
        lambda: any(
            m["author"] == "agent" and m["sources"] and m["status"] in SENT for m in messages()
        ),
    )
    steps.append(_step("sourced_reply", api.state()))

    action, answer = say(REQUEST)
    api.wait(
        "a suggestion",
        lambda: api.script_deal()["pending_proposals"]
        and not any(m["status"] == "queued" for m in messages()),
    )
    suggested = api.state()
    if len(suggested["proposals"]) != 1:
        raise Refused("refused: expected one suggestion")
    wanted = suggested["proposals"][0]
    steps.append(_step("suggestion", suggested, action, answer))

    path = f"/api/proposals/{wanted['id']}/approve"
    approved = deal(api.call("POST", path))
    state = api.state()
    steps.append(_step("approval", state, ("POST", path, None), approved))
    # The approval is what moves the card; this step is where the replay shows the new column.
    steps.append(_step("stage_changed", state))

    applied = state["deal"]["events"][-1]
    if applied["proposal_id"] != wanted["id"] or not applied["can_undo"]:
        raise Refused("refused: the approval is not the last event of the card")
    path = f"/api/events/{applied['id']}/undo"
    undone = deal(api.call("POST", path))
    steps.append(_step("undo", api.state(), ("POST", path, None), undone))

    if reset is None:
        steps.append(_step("restart", initial))
    else:
        reset()
        api.wait("the reset", api.fresh)
        steps.append(_step("restart", api.state()))
    return steps


def digest(steps: list[dict]) -> str:
    text = json.dumps(steps, sort_keys=True, separators=(",", ":"), ensure_ascii=False)
    return hashlib.sha256(text.encode()).hexdigest()


def verify(recording: dict) -> None:
    """Check the in-memory fixture for shape, hash, DEMO data and the story it tells."""

    def need(ok: bool, what: str) -> None:
        if not ok:
            raise Refused(f"invalid recording: {what}")

    need(recording.get("format") == FORMAT and recording.get("version") == VERSION, "format")
    provenance, steps = recording["provenance"], recording["steps"]
    local_origin(provenance["origin"])
    need([s["id"] for s in steps] == list(STEPS), "steps")
    need(digest(steps) == provenance["payload_sha256"], "payload_sha256")
    for step in steps:
        state = step["state"]
        # Projecting again must change nothing: no extra field, and only DEMO people.
        need(board(state["board"]) == state["board"], "board fields")
        need(many(conversation)(state["conversations"]) == state["conversations"], "chat fields")
        need(many(message)(state["messages"]) == state["messages"], "message fields")
        need(many(proposal)(state["proposals"]) == state["proposals"], "proposal fields")
        need(detail(state["deal"]) == state["deal"], "card fields")

    by_id = {s["id"]: s for s in steps}
    stage_of = {name: s["state"]["deal"]["deal"]["stage_id"] for name, s in by_id.items()}
    reply = by_id["sourced_reply"]["state"]["messages"]
    need(any(m["author"] == "agent" and m["sources"] for m in reply), "no source")
    [wanted] = by_id["suggestion"]["state"]["proposals"]
    evidence = wanted["evidence"]
    said = {
        m["id"]: m["body"]
        for m in by_id["suggestion"]["state"]["messages"]
        if m["author"] == "customer"
    }
    need(said.get(evidence["message_id"]) == evidence["body"], "evidence message")
    need(bool(evidence["quote"]) and evidence["quote"] in evidence["body"], "evidence quote")
    need(stage_of["suggestion"] == wanted["before"]["stage_id"], "stage before")
    need(stage_of["approval"] == wanted["after"]["stage_id"] != stage_of["suggestion"], "stage after")
    need(stage_of["undo"] == stage_of["suggestion"], "undo")
    need(stage_of["restart"] == stage_of["initial"], "restart")
    need(by_id["restart"]["state"]["messages"] == [], "restart messages")
