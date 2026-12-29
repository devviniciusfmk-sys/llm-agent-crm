"""Sign-in, session and every read of the board and the conversations."""
from __future__ import annotations

import os
import secrets
import threading
import time
from typing import Any, Literal

from fastapi import APIRouter, Request, Response
from pydantic import BaseModel, Field

from app.api.deps import (
    SESSION_COOKIE,
    ApiError,
    ApiRoute,
    CurrentUser,
    DbConn,
    User,
    Writer,
    csrf_token,
    not_found,
    token_hash,
)
from app.db.conversations import list_conversations, list_messages, load_conversation
from app.db.deals import board_deals, load_deal, load_deals, viewer
from app.db.passwords import hash_password, verify_password
from app.db.visibility import DEAL_VISIBLE

SESSION_SECONDS = 12 * 60 * 60
MAX_FAILURES = 5
FAILURE_WINDOW = 15 * 60
MAX_TRACKED_KEYS = 10_000
UNDOABLE = {"created", "move_stage", "reordered", "set_value", "set_owner", "edited"}
# Unknown e-mail costs the same time as a wrong password.
_DUMMY_HASH = hash_password(secrets.token_urlsafe())
# Per process: enough for one API process per installation. Lost on restart.
# Keyed by e-mail and address, so one address cannot lock the account for another. Behind a
# proxy, uvicorn needs --forwarded-allow-ips, or every client has the proxy's address.
# Dict order is last-attempt order: expired and oldest keys are at the front.
_failures: dict[tuple[str, str], list[float]] = {}
_failures_lock = threading.Lock()

router = APIRouter(route_class=ApiRoute)


class Credentials(BaseModel):
    email: str = Field(max_length=320)
    password: str = Field(max_length=1024)


def _take_attempt(key: tuple[str, str]) -> None:
    """Counts the attempt before checking the password, so parallel guesses cannot slip by."""
    now = time.monotonic()
    with _failures_lock:
        while _failures:
            oldest = next(iter(_failures))
            if now - _failures[oldest][-1] < FAILURE_WINDOW:
                break
            del _failures[oldest]
        recent = [t for t in _failures.get(key, []) if now - t < FAILURE_WINDOW]
        if len(recent) >= MAX_FAILURES:
            raise ApiError(429, "too_many_attempts", "Too many attempts. Try again later.")
        _failures.pop(key, None)
        if len(_failures) >= MAX_TRACKED_KEYS:
            del _failures[next(iter(_failures))]
        _failures[key] = [*recent, now]


def _session_body(user: User, token: str) -> dict[str, Any]:
    return {
        "user": {"id": user.id, "name": user.name, "role": user.role},
        "csrf_token": csrf_token(token),
        # No AI behind the replies: the screen says so.
        "recorded_replies": bool(os.environ.get("LLM_RECORDED_FILE"))
        or os.environ.get("LLM_MODEL") == "fake",
    }


@router.post("/api/login")
def login(
    credentials: Credentials, request: Request, response: Response, conn: DbConn
) -> dict[str, Any]:
    email = credentials.email.strip().lower()
    key = (email, request.client.host if request.client else "")
    _take_attempt(key)
    row = conn.execute(
        "SELECT id, name, role, password_hash FROM users WHERE lower(email) = %s", (email,)
    ).fetchone()
    stored = row["password_hash"] if row else _DUMMY_HASH
    if not verify_password(credentials.password, stored) or row is None:
        raise ApiError(401, "bad_credentials", "Wrong e-mail or password.")
    with _failures_lock:
        _failures.pop(key, None)
    token = secrets.token_urlsafe(32)
    with conn.transaction():
        conn.execute("DELETE FROM sessions WHERE expires_at <= now()")
        conn.execute(
            """INSERT INTO sessions (token_hash, user_id, expires_at)
               VALUES (%s, %s, now() + make_interval(secs => %s))""",
            (token_hash(token), row["id"], SESSION_SECONDS),
        )
    response.set_cookie(
        SESSION_COOKIE, token, max_age=SESSION_SECONDS, httponly=True, secure=True, samesite="lax"
    )
    return _session_body(User(row["id"], row["name"], row["role"]), token)


@router.post("/api/logout", status_code=204)
def logout(
    request: Request, user: Writer, conn: DbConn
) -> Response:
    conn.execute(
        "DELETE FROM sessions WHERE token_hash = %s",
        (token_hash(request.cookies[SESSION_COOKIE]),),
    )
    response = Response(status_code=204)
    response.delete_cookie(SESSION_COOKIE, httponly=True, secure=True, samesite="lax")
    return response


@router.get("/api/session")
def session(request: Request, user: CurrentUser) -> dict[str, Any]:
    return _session_body(user, request.cookies[SESSION_COOKIE])


@router.get("/api/board")
def board(user: CurrentUser, conn: DbConn) -> dict[str, Any]:
    stages = conn.execute("SELECT id, key, name, kind FROM stages ORDER BY position").fetchall()
    deals = board_deals(conn, user)
    for stage in stages:
        stage["deals"] = [deal for deal in deals if deal["stage_id"] == stage["id"]]
        stage["total_cents"] = sum(deal["value_cents"] for deal in stage["deals"])
    users = conn.execute("SELECT id, name, role FROM users ORDER BY name, id").fetchall()
    return {"stages": stages, "users": users}


@router.get("/api/deals/{id}")
def deal_detail(
    id: int, user: CurrentUser, conn: DbConn
) -> dict[str, Any]:
    deal = load_deal(conn, user, id)
    if deal is None:
        raise not_found()
    events = conn.execute(
        """SELECT e.id, e.actor, u.name AS user_name, e.action, e.before, e.after,
                  e.proposal_id, e.undoes_event_id, e.created_at,
                  d.archived_at IS NULL AS on_board
             FROM deal_events e
             JOIN deals d ON d.id = e.deal_id
             LEFT JOIN users u ON u.id = e.user_id
            WHERE e.deal_id = %s ORDER BY e.id""",
        (id,),
    ).fetchall()
    for event in events:
        on_board = event.pop("on_board")
        event["can_undo"] = (
            on_board and event["id"] == events[-1]["id"] and event["action"] in UNDOABLE
        )
    tasks = conn.execute(
        """SELECT id, deal_id, title, due_at, done_at, created_by FROM tasks
            WHERE deal_id = %s ORDER BY due_at, id""",
        (id,),
    ).fetchall()
    return {"deal": deal, "events": events, "tasks": tasks}


@router.get("/api/proposals")
def proposals(
    user: CurrentUser,
    conn: DbConn,
    status: Literal["pending", "approved", "rejected", "expired"] = "pending",
) -> list[dict[str, Any]]:
    rows = conn.execute(
        f"""SELECT p.id, p.deal_id, p.action, p.before, p.after, p.status, p.created_at,
                   p.evidence_message_id, p.evidence_quote, m.body
              FROM proposals p
              JOIN deals d ON d.id = p.deal_id
              JOIN messages m ON m.id = p.evidence_message_id
             WHERE p.status = %(status)s AND {DEAL_VISIBLE}
             ORDER BY p.created_at DESC, p.id DESC""",
        {**viewer(user), "status": status},
    ).fetchall()
    deals = load_deals(conn, user, [row["deal_id"] for row in rows])
    result = []
    for row in rows:
        evidence = {
            "message_id": row.pop("evidence_message_id"),
            "quote": row.pop("evidence_quote"),
            "body": row.pop("body"),
        }
        deal = deals.get(row.pop("deal_id"))
        if deal is not None:  # the owner can change between the two queries
            result.append({**row, "deal": deal, "evidence": evidence})
    return result


@router.get("/api/conversations")
def conversations(
    user: CurrentUser, conn: DbConn
) -> list[dict[str, Any]]:
    return list_conversations(conn, user)


@router.get("/api/conversations/{id}/messages")
def messages(
    id: int,
    user: CurrentUser,
    conn: DbConn,
    before: int | None = None,
) -> list[dict[str, Any]]:
    if load_conversation(conn, user, id) is None:
        raise not_found()
    return list_messages(conn, id, before)
