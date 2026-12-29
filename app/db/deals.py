"""Deals in the shape of the `Deal` schema of the contract."""
from __future__ import annotations

from typing import Any

from app.db import Conn
from app.db.visibility import CONVERSATION_VISIBLE, DEAL_VISIBLE

_SELECT = f"""
SELECT d.id, d.title, d.value_cents, d.currency, d.stage_id, d.version, d.stage_entered_at,
       d.owner_id, ct.id AS contact_id, ct.name AS contact_name, ct.phone,
       ct.opted_out_at IS NOT NULL AS opted_out,
       CASE WHEN {CONVERSATION_VISIBLE} THEN c.id END AS conversation_id,
       (SELECT count(*) FROM proposals p
         WHERE p.deal_id = d.id AND p.status = 'pending') AS pending_proposals,
       (SELECT min(t.due_at) FROM tasks t
         WHERE t.deal_id = d.id AND t.done_at IS NULL) AS next_task_due_at
  FROM deals d
  JOIN contacts ct ON ct.id = d.contact_id
  LEFT JOIN conversations c ON c.contact_id = d.contact_id
 WHERE {DEAL_VISIBLE}
"""


def viewer(user: Any) -> dict[str, Any]:
    return {"uid": user.id, "manager": user.role == "manager"}


def _deal(row: dict[str, Any]) -> dict[str, Any]:
    contact = {
        "id": row.pop("contact_id"),
        "name": row.pop("contact_name"),
        "phone": row.pop("phone"),
        "opted_out": row.pop("opted_out"),
    }
    return {**row, "contact": contact}


def board_deals(conn: Conn, user: Any) -> list[dict[str, Any]]:
    """Every visible deal that is not archived, in board order."""
    sql = _SELECT + " AND d.archived_at IS NULL ORDER BY d.position, d.id"
    return [_deal(row) for row in conn.execute(sql, viewer(user))]


def load_deals(conn: Conn, user: Any, ids: list[int]) -> dict[int, dict[str, Any]]:
    """Visible deals by id, archived ones included."""
    sql = _SELECT + " AND d.id = ANY(%(ids)s)"
    rows = conn.execute(sql, {**viewer(user), "ids": ids})
    return {row["id"]: _deal(row) for row in rows}


def load_deal(conn: Conn, user: Any, deal_id: int) -> dict[str, Any] | None:
    """None when the deal does not exist or this user may not see it: answer 404."""
    return load_deals(conn, user, [deal_id]).get(deal_id)
