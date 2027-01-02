"""Stream only visible events from crm_events to each seller."""
from __future__ import annotations

import asyncio
from types import SimpleNamespace

import pytest

from app.api import live, live_events
from tests.api_live.harness import Client, Db, make_app


def test_parse_notification():
    ok = live_events.parse_notification('{"event": "deal.changed", "id": 7, "version": 3}')
    assert ok == live_events.Event("deal.changed", 7, 3)
    assert live_events.parse_notification('{"event": "message.created", "id": 1, "version": null}').version is None
    for bad in ("nope", "[]", '{"event": "x.y", "id": 1}', '{"event": "deal.changed", "id": "1"}',
                '{"event": "deal.changed", "id": true}', '{"event": "deal.changed", "id": 1, "version": "2"}', "{}"):
        assert live_events.parse_notification(bad) is None


def test_sse_format_carries_only_id_and_version():
    assert live_events.to_sse(live_events.Event("deal.changed", 7, 3)) == 'event: deal.changed\ndata: {"id":7,"version":3}\n\n'
    assert live_events.to_sse(live_events.Event("message.created", 9, None)) == 'event: message.created\ndata: {"id":9}\n\n'


def test_hub_fans_out_and_reconnects_after_failure():
    async def scenario():
        calls = 0
        drop_link = asyncio.Event()

        async def source():
            nonlocal calls
            calls += 1
            if calls == 1:
                yield '{"event": "deal.changed", "id": 1, "version": 1}'
                yield "garbage"
                await drop_link.wait()  # drop only after both screens read the first event
                raise ConnectionError("lost")
            yield '{"event": "deal.changed", "id": 2, "version": 5}'
            await asyncio.sleep(3600)

        hub = live_events.Hub(source, retry_seconds=0.01)
        first = hub.subscribe()
        second = hub.subscribe()
        assert (await asyncio.wait_for(first.get(), 1)).id == 1
        assert (await asyncio.wait_for(second.get(), 1)).id == 1
        # The link dropped: every open screen is told to reconnect and refetch.
        drop_link.set()
        assert await asyncio.wait_for(first.get(), 1) is live_events.CLOSED
        fresh = hub.subscribe()
        assert (await asyncio.wait_for(fresh.get(), 1)).id == 2
        hub.unsubscribe(first)
        hub.unsubscribe(second)
        hub.unsubscribe(fresh)
        assert hub._task is None

    asyncio.run(scenario())


def test_slow_screen_is_cut_instead_of_losing_events():
    async def scenario():
        async def source():
            for i in range(10):
                yield f'{{"event": "deal.changed", "id": {i}, "version": 1}}'
            await asyncio.sleep(3600)

        hub = live_events.Hub(source, queue_size=3)
        queue = hub.subscribe()
        await asyncio.sleep(0.1)
        assert queue not in hub._subscribers
        seen = []
        while not queue.empty():
            seen.append(queue.get_nowait())
        assert seen[-1] is live_events.CLOSED
        hub.unsubscribe(queue)

    asyncio.run(scenario())


@pytest.fixture
def env(database_url, monkeypatch):
    monkeypatch.setenv("DATABASE_URL", database_url)
    monkeypatch.setattr(live_events, "_hub", None)
    db = Db(database_url)
    app = make_app()
    users = {n: db.user(n, r) for n, r in (("ana", "seller"), ("bia", "seller"), ("boss", "manager"))}
    return db, app, users


def names(events):
    return [e.split("\n")[0].removeprefix("event: ") for e in events]


def test_manager_sees_all_and_seller_only_what_is_theirs(env):
    db, app, u = env

    async def scenario():
        boss = Client(app, u["boss"]).open_stream()
        ana = Client(app, u["ana"]).open_stream()
        bia = Client(app, u["bia"]).open_stream()
        for s in (boss, ana, bia):
            await s.start()
        assert boss.status == 200
        # Ana's deal, with a conversation that has Ana as attendant.
        contact = db.contact("Cliente")
        deal = db.deal(contact, owner=u["ana"]["id"])
        conv = db.conversation(contact, mode="human", assignee=u["ana"]["id"])
        db.message(conv, "in", body="segredo do Ana")
        seen = {k: await s.events() for k, s in (("boss", boss), ("ana", ana), ("bia", bia))}
        for s in (boss, ana, bia):
            await s.close()
        return seen, deal, conv

    seen, deal, conv = asyncio.run(scenario())
    assert "deal.changed" in names(seen["boss"]) and "message.created" in names(seen["boss"])
    assert "conversation.changed" in names(seen["boss"])
    assert set(names(seen["ana"])) == set(names(seen["boss"]))
    assert seen["bia"] == [], f"Bia must not hear about Ana's deal: {seen['bia']}"
    payloads = "".join(seen["boss"])
    assert "segredo" not in payloads and "Cliente" not in payloads  # only {id, version}
    assert f'data: {{"id":{deal},"version":1}}' in payloads


def test_unowned_deal_is_heard_by_every_seller_and_reassignment_by_new_owner(env):
    db, app, u = env

    async def scenario():
        ana = Client(app, u["ana"]).open_stream()
        bia = Client(app, u["bia"]).open_stream()
        await ana.start()
        await bia.start()
        deal = db.deal(db.contact("Livre"), owner=None)
        await asyncio.sleep(0.5)
        db.run("UPDATE deals SET owner_id = %s, version = version + 1 WHERE id = %s", (u["ana"]["id"], deal))
        a, b = await ana.events(), await bia.events()
        await ana.close()
        await bia.close()
        return a, b

    a, b = asyncio.run(scenario())
    assert names(a) == ["deal.changed", "deal.changed"]
    assert names(b) == ["deal.changed"]  # the insert, while it was free; not the later claim by Ana


def test_ping_comment_keeps_the_connection_alive(env, monkeypatch):
    db, app, u = env
    monkeypatch.setattr(live, "PING_SECONDS", 0.1)

    async def scenario():
        stream = Client(app, u["boss"]).open_stream()
        await stream.start()
        await asyncio.sleep(0.5)
        chunks = list(stream.chunks)
        await stream.close()
        return chunks

    chunks = asyncio.run(scenario())
    assert chunks[0] == ": open\n\n" and ": ping\n\n" in chunks


def test_stream_needs_a_session(env):
    db, app, u = env
    status, body = Client(app, None).sync("GET", "/api/stream")
    assert (status, body["code"]) == (401, "unauthenticated")


def test_listener_only_listens(env):
    """The event stream never sends notifications or writes on its own."""
    import inspect
    source = inspect.getsource(live_events) + inspect.getsource(live)
    assert "pg_notify" not in source and "NOTIFY " not in source.replace("NOTIFY crm_events", "")


class FakeConn:
    def __init__(self, role="manager", broken=False):
        self.role, self.broken, self.closed = role, broken, False

    def execute(self, sql, params):
        if self.broken:
            raise ConnectionError("gone")
        return self

    def fetchone(self):
        return None if self.role is None else {"role": self.role}

    def close(self):
        self.closed = True


def test_gate_shares_one_connection_and_ends_a_dead_session():
    opened = []

    def open_connection():
        opened.append(FakeConn())
        return opened[-1]

    async def scenario():
        gate = live_events.Gate(open_connection)
        boss = SimpleNamespace(id=1, role="manager")
        event = live_events.Event("deal.changed", 1, 1)
        results = await asyncio.gather(*(gate.check(b"s", boss, event) for _ in range(20)))
        assert results == [True] * 20 and len(opened) == 1
        opened[0].role = None  # logged out or expired
        assert await gate.check(b"s", boss, None) is None
        opened[0].role = "seller"  # demoted
        assert await gate.check(b"s", boss, event) is None

    asyncio.run(scenario())


def test_gate_retries_once_then_fails_closed():
    opened = []

    def open_connection():
        opened.append(FakeConn(broken=True))
        return opened[-1]

    async def scenario():
        gate = live_events.Gate(open_connection)
        assert await gate.check(b"s", SimpleNamespace(id=1, role="manager"), None) is None

    asyncio.run(scenario())
    assert len(opened) == 2 and all(conn.closed for conn in opened)


def test_logout_ends_an_open_stream(env, monkeypatch):
    db, app, u = env
    monkeypatch.setattr(live, "PING_SECONDS", 0.1)

    async def scenario():
        stream = Client(app, u["ana"]).open_stream()
        await stream.start()
        db.run("DELETE FROM sessions WHERE user_id = %s", (u["ana"]["id"],))
        await asyncio.wait_for(asyncio.shield(stream._task), 2)

    asyncio.run(scenario())
