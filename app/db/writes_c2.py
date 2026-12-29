"""Card writes: create, edit, move, archive, undo, approve and reject.

Every function runs inside a transaction opened by the caller. Lock order is always
deal, then stage or proposal, so two requests on the same card are serialised.
"""

from __future__ import annotations

from decimal import Decimal
from typing import Any

from psycopg import Connection
from psycopg.types.json import Jsonb

Row = dict[str, Any]

# Field changed by each proposal action (contract rule 4).
PROPOSAL_FIELD = {"move_stage": "stage_id", "set_value": "value_cents", "set_owner": "owner_id"}
# Events that carry enough in "before" to be reversed. "created" is reversed by archiving.
REVERSIBLE = ("created", "move_stage", "reordered", "set_value", "set_owner", "edited")


class Refused(Exception):
    def __init__(self, status: int, code: str, message: str, deal_id: int | None = None):
        super().__init__(message)
        self.status, self.code, self.message, self.deal_id = status, code, message, deal_id


def not_found() -> Refused:
    return Refused(404, "not_found", "Not found.")


def invalid(message: str) -> Refused:
    return Refused(422, "invalid_request", message)


def lock_deal(conn: Connection, user: Any, deal_id: int) -> Row:
    """The locked card, or 404 when it does not exist or this user may not see it.

    NO KEY UPDATE, not UPDATE: the worker inserts proposals that reference the card while it
    holds proposal rows, and a full row lock here would deadlock with it.
    """
    deal = conn.execute(
        "SELECT * FROM deals WHERE id = %s FOR NO KEY UPDATE", (deal_id,)
    ).fetchone()
    if deal is None or (user.role != "manager" and deal["owner_id"] not in (None, user.id)):
        raise not_found()
    return deal


def check_current(deal: Row, version: int) -> None:
    if deal["archived_at"] is not None:
        raise not_found()
    if deal["version"] != version:
        raise stale(deal["id"])


def stale(deal_id: int) -> Refused:
    return Refused(409, "stale_version", "Someone else changed this card first.", deal_id)


def check_owner(conn: Connection, owner_id: int | None) -> None:
    if owner_id is None:
        return
    if conn.execute("SELECT 1 FROM users WHERE id = %s", (owner_id,)).fetchone() is None:
        raise invalid("Unknown owner.")


def check_reassign(user: Any, current: int | None, new: int | None) -> None:
    """Only a manager hands cards around. A seller may only claim a card that has no owner."""
    if user.role == "manager" or new == current or (current is None and new == user.id):
        return
    raise Refused(403, "forbidden", "Only a manager can change the owner of this card.")


def lock_stage(conn: Connection, stage_id: int) -> None:
    """Held while a position is computed, so two cards cannot take the same gap."""
    row = conn.execute("SELECT 1 FROM stages WHERE id = %s FOR NO KEY UPDATE", (stage_id,))
    if row.fetchone() is None:
        raise invalid("Unknown stage.")


def end_position(conn: Connection, stage_id: int) -> Decimal:
    row = conn.execute(
        "SELECT coalesce(max(position), 0) + 1 AS p FROM deals "
        "WHERE stage_id = %s AND archived_at IS NULL",
        (stage_id,),
    ).fetchone()
    return row["p"]


def position_between(
    conn: Connection,
    user: Any,
    deal_id: int,
    stage_id: int,
    above_id: int | None,
    below_id: int | None,
) -> Decimal:
    """Position next to the given neighbours. Cards hidden from the user may sit between them."""

    def neighbour(other_id: int) -> Decimal:
        row = conn.execute(
            "SELECT position FROM deals WHERE id = %s AND id <> %s AND stage_id = %s "
            "AND archived_at IS NULL AND (%s OR owner_id IS NULL OR owner_id = %s)",
            (other_id, deal_id, stage_id, user.role == "manager", user.id),
        ).fetchone()
        # Gone and hidden answer alike, so this cannot be used to probe other people's cards.
        if row is None:
            raise stale(deal_id)
        return row["position"]

    above = None if above_id is None else neighbour(above_id)
    below = None if below_id is None else neighbour(below_id)
    if above is not None and below is not None and above > below:
        raise stale(deal_id)
    if above is None and below is None:
        return end_position(conn, stage_id)

    op, agg, anchor = (">", "min", above) if above is not None else ("<", "max", below)
    other = conn.execute(
        f"SELECT {agg}(position) AS p FROM deals WHERE stage_id = %s AND id <> %s "
        f"AND archived_at IS NULL AND position {op} %s",
        (stage_id, deal_id, anchor),
    ).fetchone()["p"]
    if other is None:
        return anchor + 1 if above is not None else anchor - 1
    # Multiplication keeps numeric exact; division would round after many halvings.
    return conn.execute("SELECT (%s::numeric + %s) * 0.5 AS p", (anchor, other)).fetchone()["p"]


def add_event(
    conn: Connection,
    deal_id: int,
    user: Any,
    action: str,
    before: Row | None,
    after: Row,
    proposal_id: int | None = None,
    undoes_event_id: int | None = None,
) -> None:
    conn.execute(
        "INSERT INTO deal_events (deal_id, actor, user_id, action, before, after, proposal_id, "
        "undoes_event_id) VALUES (%s, 'user', %s, %s, %s, %s, %s, %s)",
        (
            deal_id,
            user.id,
            action,
            None if before is None else Jsonb(before),
            Jsonb(after),
            proposal_id,
            undoes_event_id,
        ),
    )


def update_deal(conn: Connection, deal_id: int, changes: Row) -> None:
    """Writes the columns and bumps the version. Keys come from this module, never from input."""
    sets = [f"{column} = %({column})s" for column in changes]
    if "stage_id" in changes and "stage_entered_at" not in changes:
        sets.append("stage_entered_at = now()")
    sets.append("version = version + 1")
    conn.execute(
        f"UPDATE deals SET {', '.join(sets)} WHERE id = %(id)s", {**changes, "id": deal_id}
    )


def create_deal(conn: Connection, user: Any, contact_id: int, title: str, value_cents: int) -> int:
    # A new card opens the contact's conversation to its owner, so a seller may only create
    # one for a contact they can already see.
    contact = conn.execute(
        "SELECT 1 FROM contacts c WHERE c.id = %(contact)s AND (%(manager)s "
        "OR EXISTS (SELECT 1 FROM deals d WHERE d.contact_id = c.id "
        "           AND d.archived_at IS NULL AND (d.owner_id IS NULL OR d.owner_id = %(uid)s)) "
        "OR EXISTS (SELECT 1 FROM conversations v WHERE v.contact_id = c.id "
        "           AND v.assignee_id = %(uid)s))",
        {"contact": contact_id, "uid": user.id, "manager": user.role == "manager"},
    ).fetchone()
    if contact is None:
        raise invalid("Unknown contact.")
    stage_id = conn.execute("SELECT id FROM stages WHERE key = 'new'").fetchone()["id"]
    lock_stage(conn, stage_id)
    owner_id = None if user.role == "manager" else user.id
    deal_id = conn.execute(
        "INSERT INTO deals (contact_id, title, value_cents, stage_id, position, owner_id) "
        "VALUES (%s, %s, %s, %s, %s, %s) RETURNING id",
        (contact_id, title, value_cents, stage_id, end_position(conn, stage_id), owner_id),
    ).fetchone()["id"]
    after = {"title": title, "value_cents": value_cents, "stage_id": stage_id, "owner_id": owner_id}
    add_event(conn, deal_id, user, "created", None, after)
    return deal_id


def edit_deal(conn: Connection, user: Any, deal_id: int, version: int, fields: Row) -> None:
    deal = lock_deal(conn, user, deal_id)
    check_current(deal, version)
    changes = {key: value for key, value in fields.items() if deal[key] != value}
    if not changes:
        return
    if "owner_id" in changes:
        check_reassign(user, deal["owner_id"], changes["owner_id"])
        check_owner(conn, changes["owner_id"])
    action = {("value_cents",): "set_value", ("owner_id",): "set_owner"}.get(
        tuple(changes), "edited"
    )
    update_deal(conn, deal_id, changes)
    add_event(conn, deal_id, user, action, {key: deal[key] for key in changes}, changes)


def place(deal: Row) -> Row:
    """Where a card is, in JSON, with what undo needs to put it back."""
    return {
        "stage_id": deal["stage_id"],
        "position": str(deal["position"]),
        "stage_entered_at": deal["stage_entered_at"].isoformat(),
    }


def move_deal(
    conn: Connection,
    user: Any,
    deal_id: int,
    version: int,
    stage_id: int,
    above_id: int | None,
    below_id: int | None,
) -> None:
    deal = lock_deal(conn, user, deal_id)
    check_current(deal, version)
    lock_stage(conn, stage_id)
    changes: Row = {"position": position_between(conn, user, deal_id, stage_id, above_id, below_id)}
    action = "reordered"
    if stage_id != deal["stage_id"]:
        changes["stage_id"] = stage_id
        action = "move_stage"
    update_deal(conn, deal_id, changes)
    moved = conn.execute("SELECT * FROM deals WHERE id = %s", (deal_id,)).fetchone()
    add_event(conn, deal_id, user, action, place(deal), place(moved))


def expire_pending(conn: Connection, deal_id: int) -> None:
    conn.execute(
        "UPDATE proposals SET status = 'expired', decided_at = now() "
        "WHERE deal_id = %s AND status = 'pending'",
        (deal_id,),
    )


def archive(conn: Connection, user: Any, deal_id: int, undoes_event_id: int | None = None) -> None:
    conn.execute(
        "UPDATE deals SET archived_at = now(), version = version + 1 WHERE id = %s", (deal_id,)
    )
    expire_pending(conn, deal_id)
    add_event(
        conn,
        deal_id,
        user,
        "archived",
        {"archived": False},
        {"archived": True},
        undoes_event_id=undoes_event_id,
    )


def archive_deal(conn: Connection, user: Any, deal_id: int, version: int) -> None:
    deal = lock_deal(conn, user, deal_id)
    check_current(deal, version)
    archive(conn, user, deal_id)


def event_to_undo(conn: Connection, user: Any, event_id: int) -> Row:
    """Locks the card and returns the event, if it is still its last one."""
    found = conn.execute("SELECT deal_id FROM deal_events WHERE id = %s", (event_id,)).fetchone()
    if found is None:
        raise not_found()
    deal_id = found["deal_id"]
    deal = lock_deal(conn, user, deal_id)
    event = conn.execute("SELECT * FROM deal_events WHERE id = %s", (event_id,)).fetchone()
    last = conn.execute(
        "SELECT max(id) AS id FROM deal_events WHERE deal_id = %s", (deal_id,)
    ).fetchone()["id"]
    if last != event_id:
        raise Refused(409, "not_last_event", "Only the last change can be undone.", deal_id)
    if deal["archived_at"] is not None or event["action"] not in REVERSIBLE:
        raise Refused(409, "not_undoable", "This change cannot be undone.", deal_id)
    return event


def undo(conn: Connection, user: Any, event: Row) -> None:
    deal_id = event["deal_id"]
    if event["action"] == "created":
        archive(conn, user, deal_id, undoes_event_id=event["id"])
        return
    deal = conn.execute("SELECT * FROM deals WHERE id = %s", (deal_id,)).fetchone()
    before, after = event["before"], event["after"]
    if event["action"] in ("move_stage", "reordered"):
        # An event written from a proposal has no position: go to the end of the old column.
        lock_stage(conn, before["stage_id"])
        changes: Row = {
            "position": Decimal(before["position"])
            if "position" in before
            else end_position(conn, before["stage_id"])
        }
        if before["stage_id"] != deal["stage_id"]:
            changes["stage_id"] = before["stage_id"]
            if "stage_entered_at" in before:
                changes["stage_entered_at"] = before["stage_entered_at"]
        update_deal(conn, deal_id, changes)
        moved = conn.execute("SELECT * FROM deals WHERE id = %s", (deal_id,)).fetchone()
        reverse_before, reverse_after = place(deal), place(moved)
    else:
        changes = {
            key: before[key] for key in ("title", "value_cents", "owner_id") if key in before
        }
        if "owner_id" in changes:
            # Undoing one's own claim is allowed; undoing a manager's assignment is not.
            own_claim = (
                event["user_id"] == user.id
                and changes["owner_id"] is None
                and deal["owner_id"] == user.id
            )
            if not own_claim:
                check_reassign(user, deal["owner_id"], changes["owner_id"])
        update_deal(conn, deal_id, changes)
        reverse_before, reverse_after = after, before
    add_event(
        conn,
        deal_id,
        user,
        event["action"],
        reverse_before,
        reverse_after,
        undoes_event_id=event["id"],
    )


def lock_proposal(conn: Connection, user: Any, proposal_id: int) -> tuple[Row, Row]:
    """The card and the proposal, locked in that order."""
    found = conn.execute("SELECT deal_id FROM proposals WHERE id = %s", (proposal_id,)).fetchone()
    if found is None:
        raise not_found()
    deal = lock_deal(conn, user, found["deal_id"])
    proposal = conn.execute(
        "SELECT * FROM proposals WHERE id = %s FOR UPDATE", (proposal_id,)
    ).fetchone()
    return deal, proposal


def already_decided(proposal: Row) -> Refused:
    code = "expired" if proposal["status"] == "expired" else "already_decided"
    return Refused(
        409, code, f"This proposal is already {proposal['status']}.", proposal["deal_id"]
    )


def applicable(conn: Connection, action: str, value: object) -> bool:
    if value is None:
        return action == "set_owner"
    if type(value) is not int or not 0 <= value < 2**63:
        return False
    if action == "set_value":
        return True
    table = "stages" if action == "move_stage" else "users"
    return conn.execute(f"SELECT 1 FROM {table} WHERE id = %s", (value,)).fetchone() is not None


def approve(conn: Connection, user: Any, proposal_id: int) -> Refused | int:
    """Returns the deal id. An expiry is returned, not raised, so that it gets committed."""
    deal, proposal = lock_proposal(conn, user, proposal_id)
    if proposal["status"] == "approved":
        return deal["id"]
    if proposal["status"] != "pending":
        raise already_decided(proposal)

    action = proposal["action"]
    field = PROPOSAL_FIELD[action]
    old, new = proposal["before"][field], proposal["after"][field]
    if deal["archived_at"] is not None or deal[field] != old or not applicable(conn, action, new):
        conn.execute(
            "UPDATE proposals SET status = 'expired', decided_at = now() WHERE id = %s",
            (proposal_id,),
        )
        return Refused(409, "expired", "The card changed after this proposal.", deal["id"])

    if action == "set_owner":
        check_reassign(user, old, new)
    conn.execute(
        "UPDATE proposals SET status = 'approved', decided_by = %s, decided_at = now() "
        "WHERE id = %s",
        (user.id, proposal_id),
    )
    if action == "move_stage":
        lock_stage(conn, new)
        changes: Row = {"position": end_position(conn, new)}
        if new != deal["stage_id"]:
            changes["stage_id"] = new
        update_deal(conn, deal["id"], changes)
        moved = conn.execute("SELECT * FROM deals WHERE id = %s", (deal["id"],)).fetchone()
        add_event(conn, deal["id"], user, action, place(deal), place(moved), proposal_id)
    else:
        update_deal(conn, deal["id"], {field: new})
        add_event(conn, deal["id"], user, action, {field: old}, {field: new}, proposal_id)
    return deal["id"]


def reject(conn: Connection, user: Any, proposal_id: int) -> None:
    _, proposal = lock_proposal(conn, user, proposal_id)
    if proposal["status"] != "pending":
        raise already_decided(proposal)
    conn.execute(
        "UPDATE proposals SET status = 'rejected', decided_by = %s, decided_at = now() "
        "WHERE id = %s",
        (user.id, proposal_id),
    )
