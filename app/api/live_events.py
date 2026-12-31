"""Live updates for the screens (block C3, rule 9).

One connection listens to the `crm_events` channel and hands each notification to every open
stream. Nothing here writes to the database. A seller only receives the events of what a seller
may see; the payload is always just `{id, version}`, so no data leaks through the stream.

All streams together use two connections: the listener and the `Gate`, which answers "is this
session still valid, and may it see this event?".
"""
from __future__ import annotations

import asyncio
import json
import logging
import os
from collections.abc import AsyncIterator, Callable
from concurrent.futures import ThreadPoolExecutor
from dataclasses import dataclass
from typing import Any

import psycopg

from app.db import connect
from app.db.visibility import CONVERSATION_VISIBLE, DEAL_VISIBLE

log = logging.getLogger(__name__)

EVENTS = frozenset(
    {"deal.changed", "proposal.changed", "message.created", "message.changed", "conversation.changed"}
)
CHANNEL = "crm_events"

@dataclass(frozen=True)
class Event:
    name: str
    id: int
    version: int | None


def parse_notification(payload: str) -> Event | None:
    """None for anything that is not a well-formed event of the contract."""
    try:
        raw = json.loads(payload)
        name, ident, version = raw["event"], raw["id"], raw.get("version")
    except (ValueError, KeyError, TypeError):
        return None
    if name not in EVENTS or isinstance(ident, bool) or not isinstance(ident, int):
        return None
    if isinstance(version, bool) or not (version is None or isinstance(version, int)):
        return None
    return Event(name, ident, version)


def to_sse(event: Event) -> str:
    data = {"id": event.id} if event.version is None else {"id": event.id, "version": event.version}
    return f"event: {event.name}\ndata: {json.dumps(data, separators=(',', ':'))}\n\n"


# Which table answers "who may see this event".
_VISIBLE_SQL = {
    "deal.changed": "SELECT 1 FROM deals d WHERE d.id = %(id)s AND " + DEAL_VISIBLE,
    "proposal.changed": (
        "SELECT 1 FROM proposals p JOIN deals d ON d.id = p.deal_id "
        "WHERE p.id = %(id)s AND " + DEAL_VISIBLE
    ),
    "conversation.changed": "SELECT 1 FROM conversations c WHERE c.id = %(id)s AND " + CONVERSATION_VISIBLE,
    "message.created": (
        "SELECT 1 FROM messages m JOIN conversations c ON c.id = m.conversation_id "
        "WHERE m.id = %(id)s AND " + CONVERSATION_VISIBLE
    ),
    "message.changed": (
        "SELECT 1 FROM messages m JOIN conversations c ON c.id = m.conversation_id "
        "WHERE m.id = %(id)s AND " + CONVERSATION_VISIBLE
    ),
}


def seller_may_see(conn: psycopg.Connection[Any], user_id: int, event: Event) -> bool:
    row = conn.execute(
        _VISIBLE_SQL[event.name], {"id": event.id, "uid": user_id, "manager": False}
    ).fetchone()
    return row is not None


_SESSION_SQL = (
    "SELECT u.role FROM sessions s JOIN users u ON u.id = s.user_id "
    "WHERE s.token_hash = %s AND s.expires_at > now() AND u.id = %s"
)


class Gate:
    """One connection for the permission questions of every stream.

    A single worker thread owns it, so the questions queue up instead of opening more
    connections, and no lock is needed.
    """

    def __init__(self, open_connection: Callable[[], Any] = connect):
        self._open = open_connection
        self._conn: Any = None
        self._worker = ThreadPoolExecutor(max_workers=1, thread_name_prefix="sse-gate")

    async def check(self, session_hash: bytes, user: Any, event: Event | None) -> bool | None:
        """None: end the stream (logged out, expired, role changed or database unreachable).
        Otherwise, whether `event` may be sent; `event` is None for a ping."""
        loop = asyncio.get_running_loop()
        return await loop.run_in_executor(self._worker, self._check, session_hash, user, event)

    def release(self) -> None:
        """Closes the connection once the last stream left. Safe to call while cancelling."""
        self._worker.submit(self._close)

    def _check(self, session_hash: bytes, user: Any, event: Event | None) -> bool | None:
        for _ in range(2):  # the second try covers a connection that died while idle
            try:
                if self._conn is None:
                    self._conn = self._open()
                row = self._conn.execute(_SESSION_SQL, (session_hash, user.id)).fetchone()
                if row is None or row["role"] != user.role:
                    return None
                if event is None or user.role == "manager":
                    return True
                return seller_may_see(self._conn, user.id, event)
            except Exception:  # noqa: BLE001 - fail closed
                log.exception("stream permission check failed")
                self._close()
        return None

    def _close(self) -> None:
        conn, self._conn = self._conn, None
        if conn is not None:
            try:
                conn.close()
            except Exception:  # noqa: BLE001
                pass


# ---------------------------------------------------------------------------------------------
# Hub: one LISTEN connection, many streams
# ---------------------------------------------------------------------------------------------

Source = Callable[[], AsyncIterator[str]]
CLOSED = object()


async def listen_source() -> AsyncIterator[str]:
    """Payloads of `NOTIFY crm_events`. Ends (raises) when the connection drops."""
    conn = await psycopg.AsyncConnection.connect(os.environ["DATABASE_URL"], autocommit=True)
    try:
        await conn.execute(f"LISTEN {CHANNEL}")
        async for notice in conn.notifies():
            yield notice.payload
    finally:
        await conn.close()


class Hub:
    def __init__(
        self,
        source: Source = listen_source,
        retry_seconds: float = 1.0,
        queue_size: int = 256,
        open_connection: Callable[[], Any] = connect,
    ):
        self.gate = Gate(open_connection)
        self._source = source
        self._retry = retry_seconds
        self._queue_size = queue_size
        self._subscribers: set[asyncio.Queue[Any]] = set()
        self._task: asyncio.Task[None] | None = None
        self._loop: asyncio.AbstractEventLoop | None = None

    def subscribe(self) -> asyncio.Queue[Any]:
        loop = asyncio.get_running_loop()
        if self._task is None or self._task.done() or self._loop is not loop:
            self._loop = loop
            self._task = loop.create_task(self._run())
        queue: asyncio.Queue[Any] = asyncio.Queue(self._queue_size)
        self._subscribers.add(queue)
        return queue

    def unsubscribe(self, queue: asyncio.Queue[Any]) -> None:
        self._subscribers.discard(queue)
        if not self._subscribers and self._task is not None:
            self._task.cancel()
            self._task = None
        if not self._subscribers:
            self.gate.release()

    def _publish(self, event: Event) -> None:
        for queue in list(self._subscribers):
            try:
                queue.put_nowait(event)
            except asyncio.QueueFull:
                # A slow screen would otherwise lose events silently: cut it, it reconnects
                # and refetches the board.
                self._drop(queue)

    def _drop(self, queue: asyncio.Queue[Any]) -> None:
        self._subscribers.discard(queue)
        while not queue.empty():
            queue.get_nowait()
        queue.put_nowait(CLOSED)

    async def _run(self) -> None:
        while True:
            try:
                async for payload in self._source():
                    event = parse_notification(payload)
                    if event is not None:
                        self._publish(event)
            except asyncio.CancelledError:
                raise
            except Exception:  # noqa: BLE001 - the listener must outlive any database error
                log.exception("crm_events listener lost; reconnecting")
            # Events sent while we were away are lost: tell the screens to refetch everything.
            for queue in list(self._subscribers):
                self._drop(queue)
            await asyncio.sleep(self._retry)


_hub: Hub | None = None


def get_hub() -> Hub:
    global _hub
    if _hub is None:
        _hub = Hub()
    return _hub
