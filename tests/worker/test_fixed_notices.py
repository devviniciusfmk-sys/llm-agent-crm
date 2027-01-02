"""One attendant notice and one opt-out confirmation. The decision phrases stay put."""
from datetime import UTC, datetime, timedelta

import pytest

from app.inbound.parse import Inbound
from app.inbound.store import store_messages
from app.rules import fixed_rule
from app.worker.policy import (
    _ATTENDANT,
    _CONFIRM,
    CONFIRM_MARK,
    CONFLICT_MARK,
    NOTICE_MARK,
    arrival_note,
    asks_for_attendant,
    attendant_notice,
    client_language,
    confirm_marked,
    conflict_marked,
    defer_human_mode,
    expired_send_leaves_human,
    keep_retry_note,
    notice_marked,
    opt_out_confirmation,
    outbound_block,
    plan_without_agent,
    resume_inbound_note,
)
from app.worker.runner import _should_confirm, _should_release

NOW = datetime(2026, 12, 30, 16, 0, tzinfo=UTC)
SALES = ("preco", "preço", "proposta", "desconto", "plano", "oferta", "r$")
DEADLINE = ("hora", "horas", "minuto", "amanha", "amanhã", "mañana", "tomorrow", "prazo")


def _clean(text: str) -> None:
    folded = text.casefold()
    for word in SALES + DEADLINE:
        assert word not in folded
    assert "?" not in text


def test_parar_stop_and_baja_languages_and_the_rule_that_exists_today():
    assert fixed_rule("Parar!") == "opt_out"
    assert fixed_rule("STOP") == "opt_out"
    assert fixed_rule("BAJA") is None
    assert client_language("Parar!") == "pt"
    assert client_language("STOP") == "en"
    assert client_language("BAJA") == "es"
    assert opt_out_confirmation("Parar!") == _CONFIRM["pt"]
    assert opt_out_confirmation("STOP") == _CONFIRM["en"]
    assert opt_out_confirmation("BAJA") == _CONFIRM["es"]
    _clean(_CONFIRM["pt"])
    _clean(_CONFIRM["es"])
    _clean(_CONFIRM["en"])


def test_exact_command_confirms_once_in_the_command_language():
    fresh = plan_without_agent(
        opted_out=False, mode="agent", rule="opt_out", body="Parar!", confirm=True
    )
    assert fresh.set_opted_out is True
    assert fresh.confirm_opt_out is True
    assert fresh.mode_human is False
    assert fresh.outbound is not None
    assert fresh.outbound.body == _CONFIRM["pt"]

    english = plan_without_agent(
        opted_out=False, mode="agent", rule="opt_out", body="STOP", confirm=True
    )
    assert english.outbound is not None
    assert english.outbound.body == _CONFIRM["en"]

    # BAJA is not an opt-out on this base. Forcing the flag only checks the sentence.
    spanish = plan_without_agent(
        opted_out=False, mode="agent", rule="opt_out", body="BAJA", confirm=True
    )
    assert spanish.outbound is not None
    assert spanish.outbound.body == _CONFIRM["es"]

    repeat = plan_without_agent(
        opted_out=True, mode="human", rule="opt_out", body="Parar!", confirm=False
    )
    assert repeat.outbound is None
    assert repeat.set_opted_out is False
    assert repeat.mode_human is True

    already = plan_without_agent(
        opted_out=True, mode="human", rule="opt_out", body="STOP", confirm=True
    )
    assert already.set_opted_out is False
    assert already.outbound is not None
    assert already.outbound.body == _CONFIRM["en"]


def test_the_runner_confirms_the_arrival_and_stays_quiet_on_a_repeat():
    marked = {"last_error": CONFIRM_MARK, "opted_out": True, "mode": "human", "body": "STOP"}
    assert _should_confirm(marked, marked, "opt_out") is True
    repeat = {"last_error": None, "opted_out": True, "mode": "agent", "body": "Parar!"}
    assert _should_confirm(repeat, repeat, "opt_out") is False
    baja = {"last_error": None, "opted_out": False, "mode": "agent", "body": "BAJA"}
    assert _should_confirm(baja, baja, None) is False
    fresh = {"last_error": None, "opted_out": False, "mode": "agent", "body": "Parar!"}
    assert _should_confirm(fresh, fresh, "opt_out") is True


def test_confirmation_leaves_when_out_and_stops_when_the_window_is_closed():
    kwargs = {
        "opted_out_at": NOW,
        "mode": "human",
        "author": "agent",
        "last_inbound_at": NOW,
        "now": NOW,
        "window": timedelta(hours=24),
    }
    assert outbound_block(confirming=True, **kwargs) is None
    assert outbound_block(confirming=False, **kwargs) == "opted_out"
    closed = dict(kwargs, last_inbound_at=NOW - timedelta(hours=25))
    assert outbound_block(confirming=True, **closed) == "window_closed"
    assert outbound_block(confirming=False, releasing=True, **kwargs) == "opted_out"


def test_attendant_notice_is_once_per_passage_in_three_languages():
    phrases = {
        "pt": "quero falar com um atendente",
        "en": "I need a human",
        "es": "Quiero hablar con un agent",
    }
    for language, text in phrases.items():
        assert fixed_rule(text) == "human_handoff"
        assert asks_for_attendant(text) is True
        assert client_language(text) == language
        notice = attendant_notice(text)
        assert notice == _ATTENDANT[language]
        _clean(notice)
        first = plan_without_agent(
            opted_out=False, mode="human", rule="human_handoff", body=text, release=True
        )
        assert first.outbound is not None
        assert first.outbound.body == notice
        assert first.mode_human is True
        assert first.release_notice is True
        assert first.set_opted_out is False
        assert first.confirm_opt_out is False
        again = plan_without_agent(
            opted_out=False, mode="human", rule="human_handoff", body=text, release=False
        )
        assert again.outbound is None
        assert again.mode_human is True


def test_notice_passes_wrong_mode_and_stops_when_the_window_is_closed():
    kwargs = {
        "opted_out_at": None,
        "mode": "human",
        "author": "agent",
        "last_inbound_at": NOW,
        "now": NOW,
        "window": timedelta(hours=24),
    }
    assert outbound_block(confirming=False, releasing=True, **kwargs) is None
    assert outbound_block(confirming=False, releasing=False, **kwargs) == "wrong_mode"
    closed = dict(kwargs, last_inbound_at=NOW - timedelta(hours=25))
    assert outbound_block(confirming=False, releasing=True, **closed) == "window_closed"


def test_a_later_message_and_media_and_a_doubt_do_not_get_the_notice():
    asked = {
        "rule": "human_handoff",
        "conflict": False,
        "handoff": False,
        "already_out": False,
        "mode": "agent",
        "body": "quero falar com um atendente",
    }
    assert defer_human_mode(**asked) is False
    assert defer_human_mode(**{**asked, "body": "[audio]"}) is False
    assert defer_human_mode(**{**asked, "body": "[image]"}) is False
    assert defer_human_mode(**{**asked, "mode": "human"}) is False
    doubt = "Talvez seja melhor parar por enquanto, quanto custa?"
    assert fixed_rule("[audio]") == "human_handoff"
    assert fixed_rule("[image]") == "human_handoff"
    assert fixed_rule(doubt) == "human_handoff"
    assert asks_for_attendant("[audio]") is False
    assert asks_for_attendant("[image]") is False
    assert asks_for_attendant(doubt) is False
    for text in ("[audio]", "[image]", doubt, "BAJA"):
        plan = plan_without_agent(
            opted_out=False, mode="agent", rule=fixed_rule(text), body=text
        )
        assert plan.outbound is None, text
        assert plan.set_opted_out is False
    state = {"opted_out": False, "mode": "human", "body": "quero falar com um atendente"}
    assert _should_release({"last_error": None}, state, "human_handoff") is False
    assert _should_release({"last_error": NOTICE_MARK}, state, "human_handoff") is True
    assert arrival_note(
        fresh_opt_out=False,
        rule="human_handoff",
        body="quero falar com um atendente",
        mode="agent",
        conflict=False,
        already_out=False,
    ) == NOTICE_MARK
    assert arrival_note(
        fresh_opt_out=False,
        rule="human_handoff",
        body="quero falar com um atendente",
        mode="human",
        conflict=False,
        already_out=False,
    ) is None
    assert arrival_note(
        fresh_opt_out=True,
        rule="opt_out",
        body="Parar!",
        mode="agent",
        conflict=False,
        already_out=False,
    ) == CONFIRM_MARK


def test_a_failed_send_keeps_the_mark_and_does_not_undo_the_opt_out():
    assert expired_send_leaves_human(CONFIRM_MARK) is False
    assert expired_send_leaves_human(NOTICE_MARK) is False
    assert expired_send_leaves_human("after_send=handoff") is True
    assert keep_retry_note(CONFIRM_MARK, "network") == f"{CONFIRM_MARK} network"
    assert keep_retry_note(NOTICE_MARK, "network") == f"{NOTICE_MARK} network"


def test_expired_inbound_lock_keeps_the_once_only_mark():
    assert resume_inbound_note(CONFIRM_MARK) == f"{CONFIRM_MARK} lock expired"
    assert resume_inbound_note(NOTICE_MARK) == f"{NOTICE_MARK} lock expired"
    assert resume_inbound_note(f"{CONFIRM_MARK} network") == f"{CONFIRM_MARK} lock expired"
    assert resume_inbound_note(None) == "lock expired"
    assert resume_inbound_note("boom") == "lock expired"
    assert confirm_marked(resume_inbound_note(CONFIRM_MARK)) is True
    assert notice_marked(resume_inbound_note(NOTICE_MARK)) is True
    assert resume_inbound_note(CONFLICT_MARK) == f"{CONFLICT_MARK} lock expired"
    assert conflict_marked(resume_inbound_note(CONFLICT_MARK)) is True
    failed = plan_without_agent(
        opted_out=True, mode="agent", rule="opt_out", body="Parar!", confirm=True
    )
    assert failed.set_opted_out is False
    assert failed.confirm_opt_out is True
    assert failed.outbound is not None


def test_identity_conflict_holds_after_the_chat_returns_to_the_agent():
    """The arrival mark, not the current mode, blocks the exit and the notice."""
    for body, rule in (
        ("Parar!", "opt_out"),
        ("quero falar com um atendente", "human_handoff"),
    ):
        assert arrival_note(
            fresh_opt_out=False,
            rule=rule,
            body=body,
            mode="agent",
            conflict=True,
            already_out=False,
        ) == CONFLICT_MARK
        held = plan_without_agent(
            opted_out=False,
            mode="agent",
            rule=rule,
            body=body,
            confirm=True,
            release=True,
            conflict=True,
        )
        assert held.set_opted_out is False
        assert held.outbound is None
        assert held.mode_human is True
        job = {"last_error": f"{CONFLICT_MARK} lock expired"}
        state = {"opted_out": False, "mode": "agent", "body": body}
        assert _should_confirm(job, state, "opt_out") is False
        assert _should_release(job, state, "human_handoff") is False
    plain = plan_without_agent(
        opted_out=False, mode="agent", rule="opt_out", body="Parar!", confirm=True
    )
    assert plain.set_opted_out is True
    assert plain.outbound is not None


def _item(body: str, provider_id: str, phone: str, *, handoff: bool = False) -> Inbound:
    return Inbound(provider_id, phone, None, "Avery", body, handoff)


def _drain(conn, sender, settings=None):
    from app.worker.runner import run_once
    from contracts.interfaces import AgentResult
    from tests.worker.test_db import SETTINGS, EmptySearch, Scripted

    agent = Scripted([AgentResult(intent="sales_interest", reply="oferta")])
    worked = 0
    while run_once(
        conn,
        agent=agent,
        search=EmptySearch(),
        sender=sender,
        fixed_rule=fixed_rule,
        settings=settings or SETTINGS,
    ):
        worked += 1
        assert worked <= 8
    return agent, worked


@pytest.fixture
def saved(monkeypatch, database_url):
    monkeypatch.setenv("DATABASE_URL", database_url)
    return database_url


def test_duplicate_webhook_confirms_parar_once(saved):
    from app.worker.runner import LocalSender
    from app.worker.store import connect

    phone = "+5511987600001"
    item = _item("Parar!", "wamid.parar", phone)
    assert store_messages([item]) == 1
    assert store_messages([item]) == 0
    with connect(saved) as conn:
        jobs = conn.execute(
            """
            SELECT j.last_error
            FROM jobs AS j
            JOIN messages AS m ON m.id = j.message_id
            WHERE j.kind = 'process_inbound'
            """
        ).fetchall()
        assert [row["last_error"] for row in jobs] == [CONFIRM_MARK]
        sender = LocalSender()
        agent, _worked = _drain(conn, sender)
        assert agent.calls == 0
        assert [sent["body"] for sent in sender.sent] == [_CONFIRM["pt"]]
        contact = conn.execute("SELECT opted_out_at FROM contacts").fetchone()
        mode = conn.execute("SELECT mode FROM conversations").fetchone()
        assert contact["opted_out_at"] is not None
        assert mode["mode"] == "agent"


def test_stop_confirms_in_english_and_a_repeat_is_silent(saved):
    from app.worker.runner import LocalSender
    from app.worker.store import connect

    phone = "+5511987600002"
    assert store_messages([_item("STOP", "wamid.stop.1", phone)]) == 1
    assert store_messages([_item("STOP", "wamid.stop.2", phone)]) == 1
    with connect(saved) as conn:
        sender = LocalSender()
        _drain(conn, sender)
        assert [sent["body"] for sent in sender.sent] == [_CONFIRM["en"]]
        outbound = conn.execute(
            "SELECT count(*) AS n FROM messages WHERE direction = 'out'"
        ).fetchone()
        assert outbound["n"] == 1
        assert conn.execute("SELECT mode FROM conversations").fetchone()["mode"] == "human"


def test_two_attendant_messages_send_one_notice(saved):
    from app.worker.runner import LocalSender
    from app.worker.store import connect

    phone = "+5511987600003"
    assert store_messages([_item("quero falar com um atendente", "wamid.h1", phone)]) == 1
    assert store_messages([_item("I need a human", "wamid.h2", phone)]) == 1
    with connect(saved) as conn:
        notes = conn.execute(
            """
            SELECT m.body, j.last_error
            FROM jobs AS j
            JOIN messages AS m ON m.id = j.message_id
            WHERE j.kind = 'process_inbound'
            ORDER BY m.id
            """
        ).fetchall()
        assert notes[0]["last_error"] == NOTICE_MARK
        assert notes[1]["last_error"] is None
        assert conn.execute("SELECT mode FROM conversations").fetchone()["mode"] == "human"
        sender = LocalSender()
        agent, _worked = _drain(conn, sender)
        assert agent.calls == 0
        assert [sent["body"] for sent in sender.sent] == [_ATTENDANT["pt"]]


def test_spanish_attendant_notice_and_a_later_question_stay_one_message(saved):
    from app.worker.runner import LocalSender
    from app.worker.store import connect

    phone = "+5511987600004"
    assert store_messages([_item("Quiero hablar con un agent", "wamid.es", phone)]) == 1
    with connect(saved) as conn:
        sender = LocalSender()
        _drain(conn, sender)
        assert [sent["body"] for sent in sender.sent] == [_ATTENDANT["es"]]
    assert store_messages([_item("quanto custa o plano?", "wamid.price", phone)]) == 1
    with connect(saved) as conn:
        sender = LocalSender()
        agent, _worked = _drain(conn, sender)
        assert agent.calls == 0
        assert sender.sent == []
        assert conn.execute(
            "SELECT count(*) AS n FROM messages WHERE direction = 'out'"
        ).fetchone()["n"] == 1
        assert conn.execute("SELECT mode FROM conversations").fetchone()["mode"] == "human"


def test_audio_image_and_exit_doubt_stay_silent(saved):
    from app.worker.runner import LocalSender
    from app.worker.store import connect

    phones = (
        ("+5511987600011", "[audio]", True),
        ("+5511987600012", "[image]", True),
        ("+5511987600013", "Talvez seja melhor parar por enquanto, quanto custa?", False),
    )
    for phone, body, handoff in phones:
        assert store_messages([_item(body, phone, phone, handoff=handoff)]) == 1
    with connect(saved) as conn:
        sender = LocalSender()
        _drain(conn, sender)
        assert sender.sent == []
        rows = conn.execute(
            """
            SELECT c.phone, v.mode, ct.opted_out_at IS NOT NULL AS opted,
                   (SELECT count(*) FROM messages m
                    WHERE m.conversation_id = v.id AND m.direction = 'out') AS outbound
            FROM contacts AS c
            JOIN conversations AS v ON v.contact_id = c.id
            JOIN contacts AS ct ON ct.id = c.id
            """
        ).fetchall()
        assert len(rows) == 3
        for row in rows:
            assert row["mode"] == "human"
            assert row["opted"] is False
            assert row["outbound"] == 0


def test_failed_confirmation_keeps_the_opt_out(saved):
    from app.worker.policy import Settings
    from app.worker.runner import LocalSender
    from app.worker.store import SendError, connect

    class Down(LocalSender):
        def send(self, *, to, recipient, body, message_id):
            raise SendError("down")

    phone = "+5511987600021"
    assert store_messages([_item("Parar!", "wamid.fail", phone)]) == 1
    with connect(saved) as conn:
        sender = Down()
        _drain(conn, sender, Settings(max_attempts=1, backoff_base_seconds=0))
        assert sender.sent == []
        contact = conn.execute("SELECT opted_out_at FROM contacts").fetchone()
        mode = conn.execute("SELECT mode FROM conversations").fetchone()
        outbound = conn.execute(
            "SELECT status FROM messages WHERE direction = 'out'"
        ).fetchone()
        assert contact["opted_out_at"] is not None
        assert mode["mode"] == "agent"
        assert outbound["status"] == "failed"


def test_closed_window_blocks_the_confirmation_and_the_notice(saved):
    from app.worker.runner import LocalSender
    from app.worker.store import connect

    assert store_messages([_item("STOP", "wamid.win.1", "+5511987600031")]) == 1
    assert store_messages(
        [_item("quero falar com um atendente", "wamid.win.2", "+5511987600032")]
    ) == 1
    with connect(saved) as conn:
        conn.execute(
            """
            UPDATE conversations
            SET last_inbound_at = clock_timestamp() - interval '25 hours'
            """
        )
        conn.commit()
        sender = LocalSender()
        _drain(conn, sender)
        assert sender.sent == []
        rows = conn.execute(
            """
            SELECT m.body, m.status, j.last_error, c.mode, ct.opted_out_at IS NOT NULL AS opted
            FROM messages AS m
            JOIN jobs AS j ON j.message_id = m.id AND j.kind = 'send_message'
            JOIN conversations AS c ON c.id = m.conversation_id
            JOIN contacts AS ct ON ct.id = c.contact_id
            ORDER BY m.id
            """
        ).fetchall()
        assert [row["status"] for row in rows] == ["failed", "failed"]
        assert {row["last_error"] for row in rows} == {"window_closed"}
        opted = [row for row in rows if row["body"] == _CONFIRM["en"]]
        notice = [row for row in rows if row["body"] == _ATTENDANT["pt"]]
        assert opted and opted[0]["opted"] is True and opted[0]["mode"] == "agent"
        assert notice and notice[0]["opted"] is False and notice[0]["mode"] == "human"


def test_a_common_message_after_opt_out_stays_blocked(saved):
    from app.worker.runner import LocalSender
    from app.worker.store import connect

    phone = "+5511987600041"
    assert store_messages([_item("Parar!", "wamid.out", phone)]) == 1
    with connect(saved) as conn:
        sender = LocalSender()
        _drain(conn, sender)
        assert len(sender.sent) == 1
    assert store_messages([_item("quanto custa o plano?", "wamid.later", phone)]) == 1
    with connect(saved) as conn:
        sender = LocalSender()
        agent, _worked = _drain(conn, sender)
        assert agent.calls == 0
        assert sender.sent == []
        assert conn.execute("SELECT mode FROM conversations").fetchone()["mode"] == "human"
        assert conn.execute("SELECT opted_out_at FROM contacts").fetchone()["opted_out_at"] is not None
        queued = conn.execute(
            """
            INSERT INTO messages (conversation_id, direction, author, body, status)
            SELECT id, 'out', 'agent', 'oferta nova', 'queued' FROM conversations
            RETURNING id
            """
        ).fetchone()
        conn.execute(
            "INSERT INTO jobs (kind, message_id) VALUES ('send_message', %s)",
            (queued["id"],),
        )
        conn.commit()
        sender = LocalSender()
        agent, _worked = _drain(conn, sender)
        assert sender.sent == []
        blocked = conn.execute(
            "SELECT m.status, j.status AS job, j.last_error FROM messages m JOIN jobs j ON j.message_id = m.id WHERE m.id = %s",
            (queued["id"],),
        ).fetchone()
        assert blocked["status"] == "failed"
        assert blocked["job"] == "done"
        assert blocked["last_error"] == "opted_out"


def test_unrecognized_text_uses_english_notices():
    assert client_language("123") == "en"
    assert opt_out_confirmation("...") == _CONFIRM["en"]
    assert attendant_notice(None) == _ATTENDANT["en"]
