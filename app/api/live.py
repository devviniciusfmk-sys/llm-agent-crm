"""Block C3: replying, taking over, tasks, numbers and the SSE stream.

The reads of conversations and messages belong to C1. Visibility comes from `app.db.visibility`:
what a seller may not see answers 404, as if it did not exist.
"""
from __future__ import annotations

import asyncio
from datetime import UTC, datetime, timedelta
from typing import Any

from fastapi import APIRouter, Request
from fastapi.responses import JSONResponse, StreamingResponse
from pydantic import BaseModel, Field, field_validator

from app.api import live_events
from app.api.deps import (
    SESSION_COOKIE,
    ApiError,
    ApiRoute,
    CurrentUser,
    DbConn,
    Writer,
    current_user,
    not_found,
    token_hash,
)
from app.db import connect
from app.db.conversations import load_conversation
from app.db.deals import viewer
from app.db.visibility import CONVERSATION_VISIBLE, DEAL_VISIBLE

router = APIRouter(prefix="/api", route_class=ApiRoute)

WINDOW = timedelta(hours=24)
PING_SECONDS = 20.0

MESSAGE_COLUMNS = "id, direction, author, body, status, sources, created_at"


def iso(value: datetime | None) -> str | None:
    return value.isoformat() if value is not None else None


def lock_conversation(conn: DbConn, user: Any, conversation_id: int) -> dict[str, Any]:
    """Locks the row (two replies, or a reply and a mode change, cannot race) and returns it
    in the contract shape. 404 when it does not exist or the seller may not see it."""
    locked = conn.execute(
        "SELECT 1 FROM conversations c WHERE c.id = %(id)s AND " + CONVERSATION_VISIBLE
        + " FOR UPDATE OF c",
        {**viewer(user), "id": conversation_id},
    ).fetchone()
    conversation = load_conversation(conn, user, conversation_id) if locked else None
    if conversation is None:
        raise not_found()
    return conversation


def window_open(conversation: dict[str, Any]) -> bool:
    until = conversation["window_open_until"]
    return until is not None and until > datetime.now(UTC)


def message_json(row: dict[str, Any]) -> dict[str, Any]:
    return {**row, "created_at": iso(row["created_at"])}


class NewMessage(BaseModel):
    body: str = Field(min_length=1, max_length=4096)

    @field_validator("body")
    @classmethod
    def not_blank(cls, value: str) -> str:
        if not value.strip():
            raise ValueError("body must not be blank")
        return value


@router.post("/conversations/{conversation_id}/messages", status_code=202)
def send_message(conversation_id: int, payload: NewMessage, user: Writer, conn: DbConn) -> Any:
    with conn.transaction():
        conversation = lock_conversation(conn, user, conversation_id)
        if conversation["mode"] != "human":
            raise ApiError(409, "agent_mode", "Take over the conversation before replying.")
        if conversation["assignee_id"] not in (None, user.id) and user.role != "manager":
            raise ApiError(409, "not_assignee", "Another person is handling this conversation.")
        if conversation["contact"]["opted_out"]:
            raise ApiError(409, "opted_out", "The customer opted out of messages.")
        if not window_open(conversation):
            raise ApiError(409, "window_closed", "The 24 h window is closed.")
        message = conn.execute(
            "INSERT INTO messages (conversation_id, direction, author, user_id, body, status) "
            f"VALUES (%s, 'out', 'user', %s, %s, 'queued') RETURNING {MESSAGE_COLUMNS}",
            (conversation_id, user.id, payload.body),
        ).fetchone()
        conn.execute("INSERT INTO jobs (kind, message_id) VALUES ('send_message', %s)", (message["id"],))
    return JSONResponse(message_json(message), status_code=202)


class ModeChange(BaseModel):
    mode: str = Field(pattern="^(agent|human)$")


@router.put("/conversations/{conversation_id}/mode")
def set_mode(conversation_id: int, payload: ModeChange, user: Writer, conn: DbConn) -> Any:
    """human = take over (the caller becomes the attendant), agent = give back."""
    with conn.transaction():
        conversation = lock_conversation(conn, user, conversation_id)
        if conversation["assignee_id"] not in (None, user.id) and user.role != "manager":
            raise ApiError(409, "not_assignee", "Another person is handling this conversation.")
        assignee = user.id if payload.mode == "human" else None
        if (conversation["mode"], conversation["assignee_id"]) != (payload.mode, assignee):
            conn.execute(
                "UPDATE conversations SET mode = %s, assignee_id = %s WHERE id = %s",
                (payload.mode, assignee, conversation_id),
            )
    # Not read again: a seller who saw it only as attendant cannot see it after giving it back.
    # This answers with what they could already see, plus the two fields they just changed.
    return {**conversation, "mode": payload.mode, "assignee_id": assignee}


# ---------------------------------------------------------------------------------------------
# Tasks
# ---------------------------------------------------------------------------------------------

TASK_COLUMNS = "id, deal_id, title, due_at, done_at, created_by"


def task_json(row: dict[str, Any]) -> dict[str, Any]:
    return {**row, "due_at": iso(row["due_at"]), "done_at": iso(row["done_at"])}


class NewTask(BaseModel):
    title: str = Field(min_length=1, max_length=200)
    due_at: datetime

    @field_validator("title")
    @classmethod
    def clean_title(cls, value: str) -> str:
        value = value.strip()
        if not value:
            raise ValueError("title must not be blank")
        return value

    @field_validator("due_at")
    @classmethod
    def has_zone(cls, value: datetime) -> datetime:
        if value.tzinfo is None:
            raise ValueError("due_at needs a time zone")
        return value.astimezone(UTC)


@router.post("/deals/{deal_id}/tasks", status_code=201)
def create_task(deal_id: int, payload: NewTask, user: Writer, conn: DbConn) -> Any:
    with conn.transaction():
        deal = conn.execute(
            "SELECT d.archived_at FROM deals d WHERE d.id = %(id)s AND " + DEAL_VISIBLE
            + " FOR SHARE OF d",
            {**viewer(user), "id": deal_id},
        ).fetchone()
        if deal is None:
            raise not_found()
        if deal["archived_at"] is not None:
            raise ApiError(409, "archived", "The deal is archived.")
        row = conn.execute(
            "INSERT INTO tasks (deal_id, title, due_at, created_by, user_id) "
            f"VALUES (%s, %s, %s, 'user', %s) RETURNING {TASK_COLUMNS}",
            (deal_id, payload.title, payload.due_at, user.id),
        ).fetchone()
    return JSONResponse(task_json(row), status_code=201)


@router.put("/tasks/{task_id}/done")
def finish_task(task_id: int, user: Writer, conn: DbConn) -> Any:
    """Rule 10: `done` is enough, there is no undo. A second call changes nothing."""
    with conn.transaction():
        row = conn.execute(
            "SELECT t.id, t.deal_id, t.title, t.due_at, t.done_at, t.created_by FROM tasks t "
            "JOIN deals d ON d.id = t.deal_id WHERE t.id = %(id)s AND " + DEAL_VISIBLE
            + " FOR UPDATE OF t",
            {**viewer(user), "id": task_id},
        ).fetchone()
        if row is None:
            raise not_found()
        if row["done_at"] is None:
            row = conn.execute(
                f"UPDATE tasks SET done_at = now() WHERE id = %s RETURNING {TASK_COLUMNS}", (task_id,)
            ).fetchone()
    return task_json(row)


# ---------------------------------------------------------------------------------------------
# Numbers
# ---------------------------------------------------------------------------------------------

# Stages a deal went through: where it was created, where it was moved, where it is now.
CONVERSION_SQL = """
WITH visible AS (
  SELECT d.id, d.stage_id FROM deals d WHERE d.archived_at IS NULL AND {deal_scope}
), entered AS (
  SELECT v.id AS deal_id, v.stage_id FROM visible v
  UNION
  SELECT e.deal_id, (e.after ->> 'stage_id')::bigint
    FROM deal_events e JOIN visible v ON v.id = e.deal_id
   WHERE e.action IN ('created', 'move_stage') AND e.after ? 'stage_id'
)
SELECT s.key,
       count(*) FILTER (WHERE true) AS entered,
       count(*) FILTER (WHERE v.stage_id = w.id) AS won
FROM stages s
CROSS JOIN (SELECT id FROM stages WHERE kind = 'won' ORDER BY position LIMIT 1) w
LEFT JOIN entered en ON en.stage_id = s.id
LEFT JOIN visible v ON v.id = en.deal_id
WHERE s.kind = 'open' AND en.deal_id IS NOT NULL
GROUP BY s.key
"""

IDLE_SQL = """
SELECT s.key, avg(extract(epoch FROM now() - last.at) / 86400.0) AS days
FROM deals d
JOIN stages s ON s.id = d.stage_id
CROSS JOIN LATERAL (
  SELECT greatest(d.stage_entered_at, coalesce(max(e.created_at), d.created_at)) AS at
    FROM deal_events e WHERE e.deal_id = d.id
) last
WHERE d.archived_at IS NULL AND s.kind = 'open' AND {deal_scope}
GROUP BY s.key
"""

FIRST_REPLY_SQL = """
SELECT percentile_cont(0.5) WITHIN GROUP (ORDER BY seconds) AS median FROM (
  SELECT extract(epoch FROM (
           SELECT min(o.created_at) FROM messages o
            WHERE o.conversation_id = c.id AND o.direction = 'out' AND o.status <> 'failed'
              AND o.created_at >= fi.created_at) - fi.created_at) AS seconds
    FROM conversations c
    JOIN LATERAL (SELECT m.created_at FROM messages m
                   WHERE m.conversation_id = c.id AND m.direction = 'in'
                   ORDER BY m.id LIMIT 1) fi ON true
   WHERE {conversation_scope}
) t WHERE seconds IS NOT NULL
"""

PROPOSALS_SQL = """
SELECT count(*) FILTER (WHERE p.status = 'approved') AS approved,
       count(*) FILTER (WHERE p.status IN ('approved', 'rejected')) AS decided
FROM proposals p JOIN deals d ON d.id = p.deal_id WHERE {deal_scope}
"""

OUTBOUND_SQL = """
SELECT count(*) AS n FROM messages m JOIN conversations c ON c.id = m.conversation_id
WHERE m.direction = 'out' AND m.status IN ('sent', 'delivered', 'read')
  AND m.created_at >= date_trunc('month', now()) AND {conversation_scope}
"""


@router.get("/metrics")
def metrics(user: CurrentUser, conn: DbConn) -> Any:
    params = viewer(user)
    fill = {"deal_scope": DEAL_VISIBLE, "conversation_scope": CONVERSATION_VISIBLE}
    keys = [r["key"] for r in conn.execute(
        "SELECT key FROM stages WHERE kind = 'open' ORDER BY position").fetchall()]

    conversion = dict.fromkeys(keys, 0.0)
    for row in conn.execute(CONVERSION_SQL.format(**fill), params):
        conversion[row["key"]] = round(row["won"] / row["entered"], 4) if row["entered"] else 0.0

    idle = dict.fromkeys(keys, 0.0)
    for row in conn.execute(IDLE_SQL.format(**fill), params):
        idle[row["key"]] = round(max(float(row["days"]), 0.0), 1)

    median = conn.execute(FIRST_REPLY_SQL.format(**fill), params).fetchone()["median"]
    proposals = conn.execute(PROPOSALS_SQL.format(**fill), params).fetchone()
    outbound = conn.execute(OUTBOUND_SQL.format(**fill), params).fetchone()["n"]
    return {
        "conversion_by_stage": conversion,
        "idle_days_by_stage": idle,
        "median_first_reply_seconds": round(float(median), 1) if median is not None else None,
        "proposals_accepted_rate": (
            round(proposals["approved"] / proposals["decided"], 4) if proposals["decided"] else None
        ),
        "outbound_service_messages_month": int(outbound),
    }


# ---------------------------------------------------------------------------------------------
# SSE
# ---------------------------------------------------------------------------------------------


async def event_stream(
    request: Request,
    user: Any,
    session_hash: bytes,
    hub: live_events.Hub,
    ping_seconds: float,
) -> Any:
    queue = hub.subscribe()
    try:
        yield ": open\n\n"
        while True:
            try:
                event = await asyncio.wait_for(queue.get(), ping_seconds)
            except TimeoutError:
                if await request.is_disconnected():
                    return
                event = None
            if event is live_events.CLOSED:
                return  # the screen reconnects and refetches the board
            # Asked before every write: a logout or an expiry ends an already open stream.
            allowed = await hub.gate.check(session_hash, user, event)
            if allowed is None:
                return
            if event is None:
                yield ": ping\n\n"
            elif allowed:
                yield live_events.to_sse(event)
    finally:
        hub.unsubscribe(queue)


def authenticate(request: Request) -> Any:
    """Not `CurrentUser`: a request-scoped dependency keeps its connection open until the
    response ends, which for a stream means one connection per open tab."""
    with connect() as conn:
        return current_user(request, conn)


@router.get("/stream")
async def stream(request: Request) -> StreamingResponse:
    user = await asyncio.to_thread(authenticate, request)
    session_hash = token_hash(request.cookies[SESSION_COOKIE])
    body = event_stream(request, user, session_hash, live_events.get_hub(), PING_SECONDS)
    return StreamingResponse(
        body,
        media_type="text/event-stream",
        headers={"Cache-Control": "no-cache", "X-Accel-Buffering": "no", "Connection": "keep-alive"},
    )
