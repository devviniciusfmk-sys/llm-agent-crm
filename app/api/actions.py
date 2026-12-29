"""Writes on cards and proposals (contract: createDeal .. rejectProposal)."""

from __future__ import annotations

from collections.abc import Callable
from typing import Annotated, Any

from fastapi import APIRouter, Response
from fastapi.encoders import jsonable_encoder
from pydantic import BaseModel, Field, StringConstraints

from app.api.deps import ApiError, ApiRoute, DbConn, User, Writer
from app.db import writes_c2 as writes
from app.db.deals import load_deal

router = APIRouter(route_class=ApiRoute)

Id = Annotated[int, Field(strict=True, ge=1, lt=2**63)]
Cents = Annotated[int, Field(strict=True, ge=0, lt=2**63)]
Title = Annotated[
    str, StringConstraints(strip_whitespace=True, min_length=1, pattern=r"^[^\x00]*$")
]
Version = Annotated[int, Field(strict=True)]


class NewDeal(BaseModel):
    contact_id: Id
    title: Title
    value_cents: Cents = 0


class DealEdit(BaseModel):
    version: Version
    # None means "not sent" for title and value; for owner_id it means "no owner".
    title: Title | None = None
    value_cents: Cents | None = None
    owner_id: Id | None = None


class Move(BaseModel):
    stage_id: Id
    version: Version
    above_id: Id | None = None
    below_id: Id | None = None


class Archive(BaseModel):
    version: Version


def view(conn: Any, user: User, deal_id: int) -> dict | None:
    return load_deal(conn, user, deal_id)


def refuse(conn: Any, user: User, refused: writes.Refused) -> ApiError:
    extra = {}
    if refused.status == 409 and refused.deal_id is not None:
        current = view(conn, user, refused.deal_id)
        if current is not None:
            extra["current"] = jsonable_encoder(current)
    return ApiError(refused.status, refused.code, refused.message, **extra)


def run(conn: Any, user: User, work: Callable[[], Any]) -> Any:
    """One transaction per request; the conflict body is read after the rollback."""
    try:
        with conn.transaction():
            return work()
    except writes.Refused as refused:
        raise refuse(conn, user, refused) from None


@router.post("/api/deals", status_code=201)
def create_deal(body: NewDeal, conn: DbConn, user: Writer) -> Any:
    def work() -> Any:
        deal_id = writes.create_deal(conn, user, body.contact_id, body.title, body.value_cents)
        return view(conn, user, deal_id)

    return run(conn, user, work)


@router.patch("/api/deals/{id}")
def edit_deal(id: int, body: DealEdit, conn: DbConn, user: Writer) -> Any:
    sent = body.model_dump(exclude_unset=True, exclude={"version"})
    fields = {key: value for key, value in sent.items() if value is not None or key == "owner_id"}

    def work() -> Any:
        writes.edit_deal(conn, user, id, body.version, fields)
        return view(conn, user, id)

    return run(conn, user, work)


@router.post("/api/deals/{id}/move")
def move_deal(id: int, body: Move, conn: DbConn, user: Writer) -> Any:
    def work() -> Any:
        writes.move_deal(conn, user, id, body.version, body.stage_id, body.above_id, body.below_id)
        return view(conn, user, id)

    return run(conn, user, work)


@router.post("/api/deals/{id}/archive", status_code=204)
def archive_deal(id: int, body: Archive, conn: DbConn, user: Writer) -> Response:
    run(conn, user, lambda: writes.archive_deal(conn, user, id, body.version))
    return Response(status_code=204)


@router.post("/api/events/{id}/undo")
def undo_event(id: int, conn: DbConn, user: Writer) -> Any:
    def work() -> Any:
        event = writes.event_to_undo(conn, user, id)
        writes.undo(conn, user, event)
        return view(conn, user, event["deal_id"])

    return run(conn, user, work)


@router.post("/api/proposals/{id}/approve")
def approve_proposal(id: int, conn: DbConn, user: Writer) -> Any:
    def work() -> Any:
        outcome = writes.approve(conn, user, id)
        if isinstance(outcome, writes.Refused):
            return outcome
        deal = view(conn, user, outcome)
        return deal

    result = run(conn, user, work)
    if isinstance(result, writes.Refused):
        raise refuse(conn, user, result)
    return result


@router.post("/api/proposals/{id}/reject", status_code=204)
def reject_proposal(id: int, conn: DbConn, user: Writer) -> Response:
    run(conn, user, lambda: writes.reject(conn, user, id))
    return Response(status_code=204)
