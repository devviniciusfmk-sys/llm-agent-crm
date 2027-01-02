from __future__ import annotations

import time
from concurrent.futures import ThreadPoolExecutor

import psycopg
import pytest
from fastapi import FastAPI
from fastapi.testclient import TestClient
from psycopg.rows import dict_row
from psycopg.types.json import Jsonb

from app.api import actions
from app.api.deps import csrf_token, token_hash


class World:
    def __init__(self, url: str) -> None:
        self.url = url
        self.db = psycopg.connect(url, autocommit=True, row_factory=dict_row)
        self.app = FastAPI()
        self.app.include_router(actions.router)
        self.manager = self.user("Morgan", "manager")
        self.avery = self.user("Avery", "seller")
        self.ben = self.user("Ben", "seller")
        self.stage = {r["key"]: r["id"] for r in self.db.execute("SELECT key, id FROM stages")}
        self.contact = self.insert("contacts", phone="+16085550100", name="Customer")
        self.conversation = self.insert("conversations", contact_id=self.contact)
        self.message = self.insert(
            "messages",
            conversation_id=self.conversation,
            direction="in",
            author="customer",
            body="please send a quote",
            status="received",
        )

    def insert(self, table: str, **row: object) -> int:
        columns, marks = ", ".join(row), ", ".join(["%s"] * len(row))
        sql = f"INSERT INTO {table} ({columns}) VALUES ({marks}) RETURNING id"
        return self.db.execute(sql, list(row.values())).fetchone()["id"]

    def user(self, name: str, role: str) -> int:
        return self.insert(
            "users", email=f"{name}@demo.test", name=name, password_hash="x", role=role
        )

    def client(self, user_id: int, csrf: bool = True) -> TestClient:
        token = f"token-{user_id}"
        self.db.execute(
            "INSERT INTO sessions VALUES (%s, %s, now() + interval '1 hour') ON CONFLICT DO NOTHING",
            (token_hash(token), user_id),
        )
        client = TestClient(self.app)
        client.cookies.set("crm_session", token)
        if csrf:
            client.headers["X-CSRF-Token"] = csrf_token(token)
        return client

    def deal(self, owner: int | None, stage: str = "new", position: int = 1) -> int:
        return self.insert(
            "deals",
            contact_id=self.contact,
            title="Solar",
            stage_id=self.stage[stage],
            position=position,
            owner_id=owner,
        )

    def proposal(self, deal: int, action: str, before: dict, after: dict) -> int:
        return self.insert(
            "proposals",
            contact_id=self.contact,
            deal_id=deal,
            deal_version=1,
            conversation_id=self.conversation,
            evidence_message_id=self.message,
            evidence_quote="please send",
            action=action,
            before=Jsonb(before),
            after=Jsonb(after),
        )

    def row(self, table: str, row_id: int) -> dict:
        return self.db.execute(f"SELECT * FROM {table} WHERE id = %s", (row_id,)).fetchone()

    def events(self, deal: int) -> list[dict]:
        sql = "SELECT * FROM deal_events WHERE deal_id = %s ORDER BY id"
        return self.db.execute(sql, (deal,)).fetchall()

    def race(self, deal: int, *calls):
        """Holds the card until every request is waiting for it, then lets them go."""
        with psycopg.connect(self.url) as holder, ThreadPoolExecutor(len(calls)) as pool:
            holder.execute("SELECT 1 FROM deals WHERE id = %s FOR UPDATE", (deal,))
            futures = [pool.submit(call) for call in calls]
            waiting = (
                "SELECT count(*) AS n FROM pg_stat_activity "
                "WHERE datname = current_database() AND wait_event_type = 'Lock'"
            )
            for _ in range(500):
                if self.db.execute(waiting).fetchone()["n"] == len(calls):
                    break
                time.sleep(0.02)
            else:
                pytest.fail("requests never waited for the card")
            holder.rollback()
            return [future.result(timeout=20) for future in futures]


@pytest.fixture
def world(database_url, monkeypatch):
    monkeypatch.setenv("DATABASE_URL", database_url)
    built = World(database_url)
    yield built
    built.db.close()


def move(client, deal, stage_id, version=1, **neighbours):
    body = {"stage_id": stage_id, "version": version, **neighbours}
    return client.post(f"/api/deals/{deal}/move", json=body)


def test_two_people_on_one_card_get_one_200_and_one_409(world):
    deal = world.deal(None)
    avery, ben = world.client(world.avery), world.client(world.ben)

    first, second = world.race(
        deal,
        lambda: move(avery, deal, world.stage["proposal"]),
        lambda: move(ben, deal, world.stage["negotiation"]),
    )

    assert sorted([first.status_code, second.status_code]) == [200, 409]
    won, lost = (first, second) if first.status_code == 200 else (second, first)
    assert lost.json()["code"] == "stale_version"
    assert lost.json()["current"]["stage_id"] == won.json()["stage_id"]
    assert world.row("deals", deal)["version"] == 2
    assert len(world.events(deal)) == 1


def test_two_approvals_apply_once(world):
    deal = world.deal(None)
    proposal = world.proposal(deal, "set_value", {"value_cents": 0}, {"value_cents": 500})
    avery, ben = world.client(world.avery), world.client(world.ben)
    url = f"/api/proposals/{proposal}/approve"

    answers = world.race(deal, lambda: avery.post(url), lambda: ben.post(url))

    assert [a.status_code for a in answers] == [200, 200]
    assert {a.json()["version"] for a in answers} == {2}
    assert len(world.events(deal)) == 1


@pytest.mark.parametrize(
    "action, field, before, after",
    [
        ("set_value", "value_cents", 0, 500000),
        ("move_stage", "stage_id", "new", "proposal"),
        ("set_owner", "owner_id", None, "ben"),
    ],
)
def test_approve_applies_the_change_with_its_proposal(world, action, field, before, after):
    deal = world.deal(None)
    if action == "move_stage":
        before, after = world.stage[before], world.stage[after]
    after = world.ben if after == "ben" else after
    proposal = world.proposal(deal, action, {field: before}, {field: after})

    approver = world.manager if action == "set_owner" else world.avery
    answer = world.client(approver).post(f"/api/proposals/{proposal}/approve")

    assert answer.status_code == 200, answer.text
    assert answer.json()[field] == after
    assert world.row("proposals", proposal)["decided_by"] == approver
    assert world.events(deal)[-1]["proposal_id"] == proposal


def test_rule_4_only_the_proposed_field_expires_a_proposal(world):
    deal = world.deal(None)
    value = world.proposal(deal, "set_value", {"value_cents": 0}, {"value_cents": 900})
    stage = world.proposal(
        deal,
        "move_stage",
        {"stage_id": world.stage["new"]},
        {"stage_id": world.stage["proposal"]},
    )
    avery = world.client(world.avery)
    assert move(avery, deal, world.stage["qualifying"]).status_code == 200

    # The stage changed: the stage proposal expires, and stays expired.
    for _ in range(2):
        answer = avery.post(f"/api/proposals/{stage}/approve")
        assert (answer.status_code, answer.json()["code"]) == (409, "expired")
        assert answer.json()["current"]["stage_id"] == world.stage["qualifying"]
    assert world.row("proposals", stage)["status"] == "expired"
    # The value did not change, although the version did.
    answer = avery.post(f"/api/proposals/{value}/approve")
    assert (answer.status_code, answer.json()["value_cents"]) == (200, 900)


def test_reject(world):
    deal = world.deal(None)
    proposal = world.proposal(deal, "set_value", {"value_cents": 0}, {"value_cents": 9})
    avery = world.client(world.avery)

    assert avery.post(f"/api/proposals/{proposal}/reject").status_code == 204
    assert world.row("proposals", proposal)["status"] == "rejected"
    for verb in ("reject", "approve"):
        answer = avery.post(f"/api/proposals/{proposal}/{verb}")
        assert (answer.status_code, answer.json()["code"]) == (409, "already_decided")
    assert world.row("deals", deal)["value_cents"] == 0


def test_create_then_undo_takes_the_card_off_the_board(world):
    avery = world.client(world.avery)
    first = world.deal(None, position=7)
    answer = avery.post("/api/deals", json={"contact_id": world.contact, "title": " Panel "})
    assert answer.status_code == 201, answer.text
    deal = answer.json()
    assert (deal["title"], deal["owner_id"], deal["stage_id"]) == (
        "Panel",
        world.avery,
        world.stage["new"],
    )
    assert world.row("deals", deal["id"])["position"] > world.row("deals", first)["position"]

    created = world.events(deal["id"])[-1]["id"]
    assert avery.post(f"/api/events/{created}/undo").status_code == 200
    assert world.row("deals", deal["id"])["archived_at"] is not None
    assert world.events(deal["id"])[-1]["undoes_event_id"] == created


def test_edit_and_undo(world):
    deal = world.deal(world.avery)
    avery = world.client(world.avery)
    body = {"version": 1, "value_cents": 700, "title": "New"}
    assert avery.patch(f"/api/deals/{deal}", json=body).status_code == 200
    assert avery.patch(f"/api/deals/{deal}", json=body).status_code == 409
    edited = world.events(deal)[-1]
    assert edited["action"] == "edited"
    assert edited["before"] == {"value_cents": 0, "title": "Solar"}

    undone = avery.post(f"/api/events/{edited['id']}/undo")

    assert (undone.json()["value_cents"], undone.json()["title"]) == (0, "Solar")
    again = avery.post(f"/api/events/{edited['id']}/undo")
    assert (again.status_code, again.json()["code"]) == (409, "not_last_event")
    assert len(world.events(deal)) == 2  # history is never removed


def test_only_a_manager_hands_cards_around(world):
    deal = world.deal(world.avery)
    avery, boss = world.client(world.avery), world.client(world.manager)
    for owner in (world.ben, None):
        answer = avery.patch(f"/api/deals/{deal}", json={"version": 1, "owner_id": owner})
        assert (answer.status_code, answer.json()["code"]) == (403, "forbidden")
    proposal = world.proposal(deal, "set_owner", {"owner_id": world.avery}, {"owner_id": world.ben})
    assert avery.post(f"/api/proposals/{proposal}/approve").status_code == 403
    assert world.row("proposals", proposal)["status"] == "pending"
    assert world.row("deals", deal)["version"] == 1

    given = boss.patch(f"/api/deals/{deal}", json={"version": 1, "owner_id": world.ben})
    assert (given.status_code, given.json()["owner_id"]) == (200, world.ben)
    assigned = world.events(deal)[-1]["id"]
    # The new owner cannot use undo to pass the card back.
    assert world.client(world.ben).post(f"/api/events/{assigned}/undo").status_code == 403


def test_seller_claims_a_free_card_and_can_undo_the_claim(world):
    deal = world.deal(None)
    avery = world.client(world.avery)
    claimed = avery.patch(f"/api/deals/{deal}", json={"version": 1, "owner_id": world.avery})
    assert (claimed.status_code, claimed.json()["owner_id"]) == (200, world.avery)

    undone = avery.post(f"/api/events/{world.events(deal)[-1]['id']}/undo")

    assert (undone.status_code, undone.json()["owner_id"]) == (200, None)


def test_hidden_neighbour_answers_like_a_missing_one(world):
    deal = world.deal(world.avery)
    hidden = world.deal(world.ben, "proposal")
    avery = world.client(world.avery)
    for neighbour in (hidden, 999999):
        answer = move(avery, deal, world.stage["proposal"], above_id=neighbour)
        assert (answer.status_code, answer.json()["code"]) == (409, "stale_version")
    assert world.events(deal) == []


def test_move_places_between_neighbours_and_undo_returns(world):
    low, high = world.deal(None, "proposal", 1), world.deal(None, "proposal", 2)
    deal = world.deal(None, "new", 5)
    avery = world.client(world.avery)
    stage = world.stage["proposal"]

    assert move(avery, deal, stage, above_id=low, below_id=high).status_code == 200
    positions = [world.row("deals", i)["position"] for i in (low, deal, high)]
    assert positions == sorted(positions) and len(set(positions)) == 3
    assert move(avery, deal, stage, version=2, above_id=high).status_code == 200
    assert world.row("deals", deal)["position"] > 2
    assert world.events(deal)[-1]["action"] == "reordered"

    assert avery.post(f"/api/events/{world.events(deal)[-1]['id']}/undo").status_code == 200
    assert world.row("deals", deal)["position"] == positions[1]
    assert avery.post(f"/api/events/{world.events(deal)[-1]['id']}/undo").status_code == 200
    assert world.row("deals", deal)["position"] > 2  # undoing the undo puts it back


def test_neighbour_that_left_the_column_is_a_conflict(world):
    deal, gone = world.deal(None), world.deal(None, "qualifying")
    answer = move(world.client(world.avery), deal, world.stage["proposal"], above_id=gone)
    assert (answer.status_code, answer.json()["code"]) == (409, "stale_version")
    assert world.events(deal) == []


def test_archive_expires_pending_proposals(world):
    deal = world.deal(None)
    proposal = world.proposal(deal, "set_value", {"value_cents": 0}, {"value_cents": 9})
    avery = world.client(world.avery)
    url = f"/api/deals/{deal}/archive"
    assert avery.post(url, json={"version": 9}).status_code == 409

    assert avery.post(url, json={"version": 1}).status_code == 204

    assert world.row("proposals", proposal)["status"] == "expired"
    assert avery.post(f"/api/proposals/{proposal}/approve").status_code == 409
    archived = world.events(deal)[-1]["id"]
    assert avery.post(f"/api/events/{archived}/undo").json()["code"] == "not_undoable"


def test_another_sellers_card_is_404_for_every_write(world):
    deal = world.deal(world.avery)
    proposal = world.proposal(deal, "set_value", {"value_cents": 0}, {"value_cents": 9})
    assert (
        world.client(world.avery)
        .patch(f"/api/deals/{deal}", json={"version": 1, "title": "x"})
        .status_code
        == 200
    )
    event = world.events(deal)[-1]["id"]
    ben = world.client(world.ben)

    answers = [
        ben.patch(f"/api/deals/{deal}", json={"version": 2, "title": "y"}),
        move(ben, deal, world.stage["proposal"], version=2),
        ben.post(f"/api/deals/{deal}/archive", json={"version": 2}),
        ben.post(f"/api/events/{event}/undo"),
        ben.post(f"/api/proposals/{proposal}/approve"),
        ben.post(f"/api/proposals/{proposal}/reject"),
        ben.post("/api/deals", json={"contact_id": world.contact, "title": "mine now"}),
    ]

    assert [a.status_code for a in answers] == [404] * 6 + [422]
    assert world.row("deals", deal)["version"] == 2
    assert world.client(world.manager).post(f"/api/proposals/{proposal}/approve").status_code == 200


def test_writes_need_session_csrf_and_valid_input(world):
    deal = world.deal(None)
    body = {"version": 1}
    url = f"/api/deals/{deal}/archive"
    assert TestClient(world.app).post(url, json=body).status_code == 401
    assert world.client(world.avery, csrf=False).post(url, json=body).status_code == 403
    avery = world.client(world.avery)
    for bad in ({"title": "  "}, {"value_cents": -1}):
        answer = avery.patch(f"/api/deals/{deal}", json={"version": 1, **bad})
        assert (answer.status_code, answer.json()["code"]) == (422, "invalid_request"), bad
    unknown = {"version": 1, "owner_id": 999999}
    refused = avery.patch(f"/api/deals/{deal}", json=unknown)
    assert (refused.status_code, refused.json()["code"]) == (403, "forbidden")
    answer = world.client(world.manager).patch(f"/api/deals/{deal}", json=unknown)
    assert (answer.status_code, answer.json()["code"]) == (422, "invalid_request")
    assert world.row("deals", deal)["owner_id"] is None
    assert move(avery, deal, 999999).status_code == 422
    assert world.row("deals", deal)["version"] == 1


def test_approving_while_the_worker_replaces_the_proposal_does_not_deadlock(world):
    deal = world.deal(None)
    old = world.proposal(deal, "set_value", {"value_cents": 0}, {"value_cents": 9})
    avery = world.client(world.avery)
    with psycopg.connect(world.url) as worker, ThreadPoolExecutor(1) as pool:
        worker.execute(
            "UPDATE proposals SET status = 'expired', decided_at = now() WHERE id = %s", (old,)
        )
        approval = pool.submit(avery.post, f"/api/proposals/{old}/approve")
        waiting = (
            "SELECT count(*) AS n FROM pg_stat_activity "
            "WHERE datname = current_database() AND wait_event_type = 'Lock'"
        )
        for _ in range(500):
            if world.db.execute(waiting).fetchone()["n"]:
                break
            time.sleep(0.02)
        worker.execute("SET lock_timeout = '10s'")
        worker.execute(
            "INSERT INTO proposals (contact_id, deal_id, deal_version, conversation_id, "
            "evidence_message_id, evidence_quote, action, before, after) "
            "SELECT contact_id, deal_id, deal_version, conversation_id, evidence_message_id, "
            "evidence_quote, action, before, after FROM proposals WHERE id = %s",
            (old,),
        )
        worker.commit()
        answer = approval.result(timeout=20)
    assert (answer.status_code, answer.json()["code"]) == (409, "expired")
    assert world.row("deals", deal)["value_cents"] == 0
