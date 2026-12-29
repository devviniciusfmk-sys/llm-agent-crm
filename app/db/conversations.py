"""Conversations and messages in the shapes of the contract."""
from __future__ import annotations

from datetime import UTC, datetime, timedelta
from typing import Any

from app.db import Conn
from app.db.deals import viewer
from app.db.visibility import CONVERSATION_VISIBLE

WINDOW = timedelta(hours=24)
MESSAGE_COLUMNS = "id, direction, author, body, status, sources, created_at"

_SELECT = f"""
SELECT c.id, c.mode, c.assignee_id, c.last_inbound_at, ct.id AS contact_id,
       ct.name AS contact_name, ct.phone, ct.opted_out_at IS NOT NULL AS opted_out,
       to_jsonb(m) AS last_message
  FROM conversations c
  JOIN contacts ct ON ct.id = c.contact_id
  LEFT JOIN LATERAL (SELECT {MESSAGE_COLUMNS} FROM messages
                      WHERE conversation_id = c.id ORDER BY id DESC LIMIT 1) m ON true
 WHERE {CONVERSATION_VISIBLE}
"""


def _conversation(row: dict[str, Any]) -> dict[str, Any]:
    last = row.pop("last_inbound_at")
    open_until = last + WINDOW if last else None
    if open_until and open_until <= datetime.now(UTC):
        open_until = None
    contact = {
        "id": row.pop("contact_id"),
        "name": row.pop("contact_name"),
        "phone": row.pop("phone"),
        "opted_out": row.pop("opted_out"),
    }
    return {**row, "contact": contact, "window_open_until": open_until}


def list_conversations(conn: Conn, user: Any) -> list[dict[str, Any]]:
    sql = _SELECT + " ORDER BY m.created_at DESC NULLS LAST, c.id DESC"
    return [_conversation(row) for row in conn.execute(sql, viewer(user))]


def load_conversation(conn: Conn, user: Any, conversation_id: int) -> dict[str, Any] | None:
    """None when it does not exist or this user may not see it: answer 404."""
    sql = _SELECT + " AND c.id = %(id)s"
    row = conn.execute(sql, {**viewer(user), "id": conversation_id}).fetchone()
    return _conversation(row) if row else None


def list_messages(conn: Conn, conversation_id: int, before: int | None) -> list[dict[str, Any]]:
    """Up to 50, oldest first. The caller checks visibility with load_conversation."""
    sql = f"""SELECT {MESSAGE_COLUMNS} FROM messages
               WHERE conversation_id = %(id)s AND (%(before)s::bigint IS NULL OR id < %(before)s)
               ORDER BY id DESC LIMIT 50"""
    return conn.execute(sql, {"id": conversation_id, "before": before}).fetchall()[::-1]


def load_message(conn: Conn, message_id: int) -> dict[str, Any] | None:
    """No visibility check: for a message the caller just wrote."""
    sql = f"SELECT {MESSAGE_COLUMNS} FROM messages WHERE id = %s"
    return conn.execute(sql, (message_id,)).fetchone()
