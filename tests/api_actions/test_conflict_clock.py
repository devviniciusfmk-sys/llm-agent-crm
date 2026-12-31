"""A 409 current uses the same clock text as the 200 for that card."""

from __future__ import annotations

from datetime import UTC, datetime
from typing import Any

from fastapi import APIRouter, FastAPI
from fastapi.testclient import TestClient

from app.api.deps import ApiError, ApiRoute, response_json

MOMENT = datetime(2026, 12, 31, 16, 18, 7, 123456, tzinfo=UTC)
DUE = datetime(2026, 12, 31, 18, 0, tzinfo=UTC)


def _client() -> TestClient:
    deal = {"id": 1, "stage_entered_at": MOMENT, "next_task_due_at": DUE}
    router = APIRouter(route_class=ApiRoute)

    @router.get("/ok")
    def ok() -> Any:
        return deal

    @router.get("/conflict")
    def conflict() -> Any:
        raise ApiError(409, "stale_version", "Someone else changed this card first.", current=deal)

    @router.get("/conflict-ready")
    def conflict_ready() -> Any:
        # actions.refuse encodes current before the error handler encodes the body again.
        raise ApiError(
            409,
            "stale_version",
            "Someone else changed this card first.",
            current=response_json(deal),
        )

    app = FastAPI()
    app.include_router(router)
    return TestClient(app)


def test_conflict_clock_matches_the_ok_clock() -> None:
    client = _client()
    ok = client.get("/ok")
    conflict = client.get("/conflict")
    ready = client.get("/conflict-ready")
    assert ok.status_code == 200
    assert conflict.status_code == 409
    assert ready.status_code == 409

    ok_entered = ok.json()["stage_entered_at"]
    ok_due = ok.json()["next_task_due_at"]
    for answer in (conflict, ready):
        current = answer.json()["current"]
        assert current["stage_entered_at"] == ok_entered
        assert current["next_task_due_at"] == ok_due
        assert ok_entered in answer.text
        assert ok_due in answer.text

    assert ok_entered.endswith("Z") and ok_due.endswith("Z")
    assert "+00:00" not in ok.text
    assert "+00:00" not in conflict.text
    assert "+00:00" not in ready.text
