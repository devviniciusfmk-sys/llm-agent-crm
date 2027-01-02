"""Test helpers: a tiny ASGI client (no httpx needed) and seeding by SQL."""
from __future__ import annotations

import asyncio
import json
from typing import Any

import psycopg
from fastapi import FastAPI
from psycopg.rows import dict_row

from app.api import live
from app.api.deps import SESSION_COOKIE, csrf_token, token_hash


def make_app() -> FastAPI:
    app = FastAPI()
    app.include_router(live.router)
    return app


class Db:
    def __init__(self, url: str) -> None:
        self.url = url
        self.conn = psycopg.connect(url, autocommit=True, row_factory=dict_row)

    def one(self, sql: str, params: Any = None) -> dict[str, Any]:
        return self.conn.execute(sql, params).fetchone()  # type: ignore[return-value]

    def all(self, sql: str, params: Any = None) -> list[dict[str, Any]]:
        return self.conn.execute(sql, params).fetchall()

    def run(self, sql: str, params: Any = None) -> None:
        self.conn.execute(sql, params)

    def user(self, name: str, role: str) -> dict[str, Any]:
        uid = self.one(
            "INSERT INTO users (email, name, password_hash, role) VALUES (%s, %s, 'x', %s) RETURNING id",
            (f"{name}@x.test", name, role),
        )["id"]
        token = f"token-{name}"
        self.run(
            "INSERT INTO sessions (token_hash, user_id, expires_at) VALUES (%s, %s, now() + interval '1 day')",
            (token_hash(token), uid),
        )
        return {"id": uid, "token": token, "csrf": csrf_token(token)}

    def contact(self, name: str, opted_out: bool = False) -> int:
        n = self.one("SELECT count(*) AS n FROM contacts")["n"]
        return self.one(
            "INSERT INTO contacts (phone, name, opted_out_at) VALUES (%s, %s, "
            + ("now()" if opted_out else "NULL") + ") RETURNING id",
            (f"+160855501{n:02d}", name),
        )["id"]

    def conversation(self, contact_id: int, mode: str = "agent", assignee: int | None = None,
                     inbound_ago: str | None = "1 hour") -> int:
        last = f"now() - interval '{inbound_ago}'" if inbound_ago else "NULL"
        return self.one(
            f"INSERT INTO conversations (contact_id, mode, assignee_id, last_inbound_at) "
            f"VALUES (%s, %s, %s, {last}) RETURNING id",
            (contact_id, mode, assignee),
        )["id"]

    def message(self, conversation_id: int, direction: str, body: str = "hi", status: str = "received",
                ago: str = "30 minutes", user_id: int | None = None) -> int:
        author = "customer" if direction == "in" else ("user" if user_id else "agent")
        return self.one(
            "INSERT INTO messages (conversation_id, direction, author, user_id, body, status, created_at) "
            f"VALUES (%s, %s, %s, %s, %s, %s, now() - interval '{ago}') RETURNING id",
            (conversation_id, direction, author, user_id, body, status),
        )["id"]

    def deal(self, contact_id: int, owner: int | None, stage: str = "new", archived: bool = False) -> int:
        return self.one(
            "INSERT INTO deals (contact_id, title, stage_id, position, owner_id, archived_at) "
            "VALUES (%s, 'Deal', (SELECT id FROM stages WHERE key = %s), 1, %s, "
            + ("now()" if archived else "NULL") + ") RETURNING id",
            (contact_id, stage, owner),
        )["id"]


class Client:
    def __init__(self, app: FastAPI, user: dict[str, Any] | None) -> None:
        self.app, self.user = app, user

    def _scope(self, method: str, path: str, query: str, write: bool) -> dict[str, Any]:
        headers = [(b"host", b"test")]
        if self.user:
            headers.append((b"cookie", f"{SESSION_COOKIE}={self.user['token']}".encode()))
            if write:
                headers.append((b"x-csrf-token", self.user["csrf"].encode()))
        headers.append((b"content-type", b"application/json"))
        return {"type": "http", "asgi": {"version": "3.0"}, "http_version": "1.1", "method": method,
                "path": path, "raw_path": path.encode(), "query_string": query.encode(),
                "headers": headers, "scheme": "http", "server": ("test", 80), "client": ("c", 1)}

    async def call(self, method: str, path: str, body: Any = None, query: str = "") -> tuple[int, Any]:
        raw = json.dumps(body).encode() if body is not None else b""
        sent = False

        async def receive() -> dict[str, Any]:
            nonlocal sent
            if not sent:
                sent = True
                return {"type": "http.request", "body": raw, "more_body": False}
            await asyncio.sleep(3600)
            return {"type": "http.disconnect"}

        out: dict[str, Any] = {"status": 0, "body": b""}

        async def send(message: dict[str, Any]) -> None:
            if message["type"] == "http.response.start":
                out["status"] = message["status"]
            elif message["type"] == "http.response.body":
                out["body"] += message.get("body", b"")

        write = method not in ("GET", "HEAD")
        await self.app(self._scope(method, path, query, write), receive, send)
        data = json.loads(out["body"]) if out["body"] else None
        return out["status"], data

    def sync(self, method: str, path: str, body: Any = None, query: str = "") -> tuple[int, Any]:
        return asyncio.run(self.call(method, path, body, query))

    def open_stream(self) -> Stream:
        return Stream(self)


class Stream:
    """An open SSE connection. Chunks arrive in `chunks`."""

    def __init__(self, client: Client) -> None:
        self.client = client
        self.chunks: list[str] = []
        self.status = 0
        self._disconnect = asyncio.Event()
        self._task: asyncio.Task[None] | None = None

    async def start(self) -> None:
        async def receive() -> dict[str, Any]:
            await self._disconnect.wait()
            return {"type": "http.disconnect"}

        async def send(message: dict[str, Any]) -> None:
            if message["type"] == "http.response.start":
                self.status = message["status"]
            elif message["type"] == "http.response.body" and message.get("body"):
                self.chunks.append(message["body"].decode())

        scope = self.client._scope("GET", "/api/stream", "", False)
        self._task = asyncio.get_running_loop().create_task(self.client.app(scope, receive, send))
        for _ in range(100):
            if self.chunks or self._task.done():
                return
            await asyncio.sleep(0.02)

    async def events(self, wait: float = 1.0) -> list[str]:
        await asyncio.sleep(wait)
        return "".join(self.chunks).replace(": open\n\n", "").split("\n\n")[:-1] or []

    async def close(self) -> None:
        self._disconnect.set()
        if self._task:
            try:
                await asyncio.wait_for(self._task, 2)
            except (TimeoutError, asyncio.CancelledError):
                self._task.cancel()
