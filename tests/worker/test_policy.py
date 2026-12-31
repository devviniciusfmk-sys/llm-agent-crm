from datetime import UTC, datetime, timedelta

import pytest

from app.agent.policy import confirmation_for_saved
from app.worker.policy import (
    DealSnapshot,
    JobView,
    MessageSnap,
    MsgView,
    ProposalSpec,
    StageSnapshot,
    align_proposal,
    block_reason,
    deal_title,
    delivery_target,
    handoff_marked,
    keep_handoff_mark,
    lock_expired,
    plan_from_agent,
    plan_without_agent,
    quote_prefix,
    runnable,
    select_open_deal,
    should_call_agent,
    sources_for,
    sweep_outcome,
    window_open,
)
from app.worker.store import CLAIM_SQL
from contracts.interfaces import AgentResult, ProposedChange

NOW = datetime(2026, 12, 29, 15, 0, tzinfo=UTC)


def _stages() -> dict[str, StageSnapshot]:
    return {
        "new": StageSnapshot(1, "new", "open"),
        "qualifying": StageSnapshot(2, "qualifying", "open"),
        "proposal": StageSnapshot(3, "proposal", "open"),
        "won": StageSnapshot(5, "won", "won"),
        "lost": StageSnapshot(6, "lost", "lost"),
    }


def _message(body: str, message_id: int = 10) -> dict[int, MessageSnap]:
    return {
        message_id: MessageSnap(message_id, 4, "in", "customer", body),
    }


def _deal(deal_id: int, stage_key: str, kind: str, created_at: datetime) -> DealSnapshot:
    stage_id = _stages()[stage_key].id
    return DealSnapshot(
        id=deal_id,
        version=3,
        stage_id=stage_id,
        stage_key=stage_key,
        stage_kind=kind,
        value_cents=1000,
        created_at=created_at,
    )


def test_window_closes_at_24_hours():
    assert window_open(None, NOW) is False
    assert window_open(NOW - timedelta(hours=23, minutes=59), NOW) is True
    assert window_open(NOW - timedelta(hours=24), NOW) is False
    assert window_open(NOW - timedelta(hours=25), NOW) is False


def test_send_is_blocked_by_opt_out_window_and_mode():
    open_at = NOW - timedelta(hours=1)
    assert block_reason(
        opted_out_at=NOW, mode="agent", author="agent", last_inbound_at=open_at, now=NOW
    ) == "opted_out"
    assert block_reason(
        opted_out_at=None, mode="agent", author="agent",
        last_inbound_at=NOW - timedelta(hours=24), now=NOW,
    ) == "window_closed"
    assert block_reason(
        opted_out_at=None, mode="human", author="agent", last_inbound_at=open_at, now=NOW
    ) == "wrong_mode"
    assert block_reason(
        opted_out_at=None, mode="agent", author="user", last_inbound_at=open_at, now=NOW
    ) == "wrong_mode"
    assert block_reason(
        opted_out_at=None, mode="human", author="user", last_inbound_at=open_at, now=NOW
    ) is None
    assert block_reason(
        opted_out_at=None, mode="agent", author="agent", last_inbound_at=open_at, now=NOW
    ) is None


def test_delivery_uses_recipient_when_there_is_no_phone():
    assert delivery_target("+5511999990000", "user.1") == ("+5511999990000", None)
    assert delivery_target(None, "user.1") == (None, "user.1")


def test_quote_is_the_start_of_the_body_and_missing_chunks_drop():
    body = "A garantia cobre 25 anos. " + ("x" * 300)
    quote = quote_prefix(body, 20)
    assert body.startswith(quote)
    assert len(quote) == 20
    chunks = {2: ("Garantia", body), 9: ("Outro", "texto")}
    sources = sources_for((9, 2, 2, 7), chunks, 20)
    assert [item["chunk_id"] for item in sources] == [9, 2]
    assert sources[1]["document_title"] == "Garantia"
    assert sources[1]["quote"] == body[:20]


def test_newest_open_deal_wins_and_closed_deals_do_not():
    older = _deal(1, "qualifying", "open", NOW - timedelta(days=2))
    newer = _deal(2, "proposal", "open", NOW - timedelta(days=1))
    won = _deal(3, "won", "won", NOW)
    archived = DealSnapshot(4, 1, 1, "new", "open", 0, NOW, archived=True)
    assert select_open_deal([older, won, newer, archived]).id == 2
    assert select_open_deal([won, archived]) is None


def test_sales_interest_creates_a_deal_only_when_none_is_open():
    body = "pode mandar a proposta, minha conta é 600 reais"
    created = plan_from_agent(
        AgentResult(intent="sales_interest", reply="Segue.", source_chunk_ids=(2,)),
        open_deal=None,
        messages=_message(body),
        stages=_stages(),
        conversation_id=4,
    )
    assert created.create_deal is True
    assert created.deal_id is None
    assert created.outbound is not None
    assert created.outbound.chunk_ids == (2,)

    existing = _deal(8, "qualifying", "open", NOW)
    kept = plan_from_agent(
        AgentResult(intent="sales_interest", reply="Segue."),
        open_deal=existing,
        messages=_message(body),
        stages=_stages(),
        conversation_id=4,
    )
    assert kept.create_deal is False
    assert kept.deal_id == 8


ACK = "Anotei o pedido e deixei a sugestão para uma pessoa confirmar."
HANDOFF = "Vou chamar uma pessoa da equipe para cuidar disso."


@pytest.mark.parametrize("intent", ["support", "other"])
def test_a_confirmation_without_a_saved_suggestion_calls_a_person(intent):
    body = "quero uma proposta"
    plan = plan_from_agent(
        AgentResult(
            intent=intent,
            reply=ACK,
            changes=(ProposedChange("move_stage", "proposal", None, 10, body),),
        ),
        open_deal=None,
        messages=_message(body),
        stages=_stages(),
        conversation_id=4,
    )
    assert plan.create_deal is False
    assert plan.proposals == ()
    assert plan.compose_after_save is True
    assert plan.outbound is None
    assert plan.asked_proposals == 1
    assert plan.asked_follow_up is False
    assert plan.mode_human is False
    sentence, person = confirmation_for_saved(
        saved_proposals=0,
        saved_follow_up=False,
        asked_proposals=plan.asked_proposals,
        asked_follow_up=plan.asked_follow_up,
        customer_text=body,
    )
    assert sentence == HANDOFF
    assert person is True
    assert ACK not in sentence


def test_a_saved_suggestion_keeps_the_confirmation():
    body = "quero uma proposta"
    plan = plan_from_agent(
        AgentResult(
            intent="sales_interest",
            reply=ACK,
            changes=(ProposedChange("move_stage", "proposal", None, 10, body),),
        ),
        open_deal=None,
        messages=_message(body),
        stages=_stages(),
        conversation_id=4,
    )
    assert plan.create_deal is True
    assert len(plan.proposals) == 1
    assert plan.compose_after_save is True
    assert plan.outbound is None
    assert plan.asked_proposals == 1
    assert plan.handoff_after_send is False
    sentence, person = confirmation_for_saved(
        saved_proposals=1,
        saved_follow_up=False,
        asked_proposals=plan.asked_proposals,
        asked_follow_up=plan.asked_follow_up,
        customer_text=body,
    )
    assert sentence == ACK
    assert person is False


@pytest.mark.parametrize(
    ("body", "reply", "handoff"),
    [
        (
            "quiero una propuesta",
            "Registré su propuesta para que el equipo la evalúe.",
            "Voy a llamar a una persona del equipo para ocuparse de esto.",
        ),
        (
            "I need a proposal",
            "I registered your proposal for the team to review.",
            "I will call someone from the team to take care of this.",
        ),
        (
            "quiero una propuesta",
            "Anoté el pedido y dejé la sugerencia para que una persona la confirme.",
            "Voy a llamar a una persona del equipo para ocuparse de esto.",
        ),
    ],
)
def test_an_unsaved_change_calls_a_person_in_the_customer_language(body, reply, handoff):
    plan = plan_from_agent(
        AgentResult(
            intent="other",
            reply=reply,
            changes=(ProposedChange("move_stage", "proposal", None, 10, body),),
        ),
        open_deal=None,
        messages=_message(body),
        stages=_stages(),
        conversation_id=4,
    )
    assert plan.proposals == ()
    assert plan.compose_after_save is True
    assert plan.outbound is None
    assert plan.asked_proposals == 1
    sentence, person = confirmation_for_saved(
        saved_proposals=0,
        saved_follow_up=False,
        asked_proposals=plan.asked_proposals,
        asked_follow_up=False,
        customer_text=body,
    )
    assert sentence == handoff
    assert person is True
    assert reply not in sentence


@pytest.mark.parametrize("intent", ["support", "other"])
def test_free_text_is_not_sent_when_the_change_is_not_saved(intent):
    body = "Qual é a garantia dos painéis? Pode registrar o pedido de proposta?"
    reply = "Registrei sua proposta para a equipe avaliar."
    plan = plan_from_agent(
        AgentResult(
            intent=intent,
            reply=reply,
            changes=(ProposedChange("move_stage", "proposal", None, 10, body),),
        ),
        open_deal=None,
        messages=_message(body),
        stages=_stages(),
        conversation_id=4,
    )
    assert plan.create_deal is False
    assert plan.proposals == ()
    assert plan.compose_after_save is True
    assert plan.outbound is None
    assert plan.asked_proposals == 1
    sentence, person = confirmation_for_saved(
        saved_proposals=0,
        saved_follow_up=False,
        asked_proposals=1,
        asked_follow_up=False,
        customer_text=body,
    )
    assert sentence == HANDOFF
    assert person is True
    assert reply not in sentence


def test_a_saved_change_drops_the_model_text():
    body = "Quero um orçamento para a minha casa."
    reply = "Registrei sua proposta para a equipe avaliar."
    plan = plan_from_agent(
        AgentResult(
            intent="sales_interest",
            reply=reply,
            changes=(ProposedChange("move_stage", "proposal", None, 10, body),),
        ),
        open_deal=None,
        messages=_message(body),
        stages=_stages(),
        conversation_id=4,
    )
    assert plan.create_deal is True
    assert len(plan.proposals) == 1
    assert plan.compose_after_save is True
    assert plan.outbound is None
    assert plan.asked_proposals == 1
    sentence, person = confirmation_for_saved(
        saved_proposals=1,
        saved_follow_up=False,
        asked_proposals=1,
        asked_follow_up=False,
        customer_text=body,
    )
    assert sentence == ACK
    assert person is False
    assert reply not in sentence
    assert plan.handoff_after_send is False


def test_repeated_and_invalid_proposals():
    body = "pode mandar a proposta, minha conta é 600 reais"
    result = AgentResult(
        intent="sales_interest",
        reply="Ok.",
        changes=(
            ProposedChange("move_stage", "won", None, 10, "pode mandar a proposta"),
            ProposedChange("move_stage", "proposal", None, 10, "pode mandar a proposta"),
            ProposedChange("set_value", None, 60000, 10, "600 reais"),
            ProposedChange("set_value", None, 100, 10, "frase que não está"),
            ProposedChange("move_stage", "qualifying", None, 99, "pode mandar"),
        ),
        follow_up_title="Ligar",
        follow_up_in_hours=4,
    )
    plan = plan_from_agent(
        result,
        open_deal=None,
        messages=_message(body),
        stages=_stages(),
        conversation_id=4,
    )
    assert plan.compose_after_save is True
    assert plan.outbound is None
    assert plan.asked_proposals == 5
    assert plan.asked_follow_up is True
    assert [item.action for item in plan.proposals] == ["move_stage", "set_value"]
    move, value = plan.proposals
    assert move.before == {"stage_id": 1}
    assert move.after == {"stage_id": 3}
    assert value.before == {"value_cents": 0}
    assert value.after == {"value_cents": 60000}
    assert plan.task is not None
    assert plan.task.in_hours == 4


def test_proposal_before_follows_the_deal_read_in_the_write():
    move = ProposalSpec("move_stage", {"stage_id": 1}, {"stage_id": 3}, 10, "pode mandar")
    aligned = align_proposal(move, stage_id=2, value_cents=0)
    assert aligned is not None
    assert aligned.before == {"stage_id": 2}
    assert aligned.after == {"stage_id": 3}
    assert align_proposal(move, stage_id=3, value_cents=0) is None

    value = ProposalSpec("set_value", {"value_cents": 0}, {"value_cents": 60000}, 10, "600 reais")
    refreshed = align_proposal(value, stage_id=2, value_cents=15000)
    assert refreshed is not None
    assert refreshed.before == {"value_cents": 15000}


def test_opt_out_and_handoff_do_not_call_the_agent_or_send():
    assert should_call_agent(opted_out=True, mode="agent", rule=None) is False
    assert should_call_agent(opted_out=False, mode="human", rule=None) is False
    assert should_call_agent(opted_out=False, mode="agent", rule="opt_out") is False
    assert should_call_agent(opted_out=False, mode="agent", rule="human_handoff") is False
    assert should_call_agent(opted_out=False, mode="agent", rule=None) is True

    opted = plan_without_agent(opted_out=False, mode="agent", rule="opt_out")
    assert opted.set_opted_out is True
    assert opted.mode_human is False
    assert opted.outbound is None

    split = plan_without_agent(opted_out=False, mode="human", rule="opt_out", body="Parar!")
    assert split.set_opted_out is False
    assert split.mode_human is True
    assert split.outbound is None
    assert split.confirm_opt_out is False

    returned = plan_without_agent(
        opted_out=False, mode="agent", rule="opt_out", body="Parar!", conflict=True
    )
    assert returned.set_opted_out is False
    assert returned.outbound is None
    assert returned.mode_human is True
    assert should_call_agent(opted_out=False, mode="agent", rule=None, conflict=True) is False

    again = plan_without_agent(opted_out=True, mode="agent", rule=None)
    assert again.set_opted_out is False
    assert again.mode_human is True

    handoff = plan_without_agent(opted_out=False, mode="agent", rule="human_handoff")
    assert handoff.set_opted_out is False
    assert handoff.mode_human is True
    assert handoff.outbound is None

    silent = plan_from_agent(
        AgentResult(intent="opt_out", reply="tchau", handoff=False),
        open_deal=None,
        messages=_message("parar"),
        stages=_stages(),
        conversation_id=4,
    )
    assert silent.outbound is None
    assert silent.set_opted_out is True
    assert silent.mode_human is False

    parting = plan_from_agent(
        AgentResult(intent="other", reply="Vou chamar alguém.", handoff=True),
        open_deal=None,
        messages=_message("atendente"),
        stages=_stages(),
        conversation_id=4,
    )
    assert parting.handoff_after_send is True
    assert parting.mode_human is False
    assert parting.outbound is not None

    quiet = plan_from_agent(
        AgentResult(intent="human_handoff", reply=None, handoff=False),
        open_deal=None,
        messages=_message("atendente"),
        stages=_stages(),
        conversation_id=4,
    )
    assert quiet.mode_human is True
    assert quiet.outbound is None


def test_support_without_a_deal_does_not_invent_one():
    plan = plan_from_agent(
        AgentResult(
            intent="support",
            reply="Vou ver.",
            changes=(ProposedChange("set_value", None, 10, 10, "quero"),),
            follow_up_title="Voltar",
            follow_up_in_hours=2,
        ),
        open_deal=None,
        messages=_message("quero ajuda"),
        stages=_stages(),
        conversation_id=4,
    )
    assert plan.create_deal is False
    assert plan.proposals == ()
    assert plan.task is None
    assert plan.compose_after_save is True
    assert plan.outbound is None
    assert plan.asked_proposals == 1
    assert plan.asked_follow_up is True
    sentence, person = confirmation_for_saved(
        saved_proposals=0,
        saved_follow_up=False,
        asked_proposals=plan.asked_proposals,
        asked_follow_up=plan.asked_follow_up,
        customer_text="quero ajuda",
    )
    assert sentence == HANDOFF
    assert person is True
    assert "Vou ver." not in sentence


def test_the_sentence_follows_the_saved_counts_in_three_languages():
    """The wording is fixed by the counts. No model sentence is an input."""
    ack = {
        "pt": "Anotei o pedido e deixei a sugestão para uma pessoa confirmar.",
        "es": "Anoté el pedido y dejé la sugerencia para que una persona la confirme.",
        "en": "I noted the request and left the suggestion for a person to confirm.",
    }
    follow = {
        "pt": "Registrei o retorno para a equipe.",
        "es": "Registré el seguimiento para el equipo.",
        "en": "I recorded the follow-up for the team.",
    }
    both = {
        "pt": "Anotei o pedido para uma pessoa confirmar e registrei o retorno.",
        "es": "Anoté el pedido para que una persona lo confirme y registré el seguimiento.",
        "en": "I noted the request for a person to confirm and recorded the follow-up.",
    }
    rest = {
        "pt": " O restante vai para uma pessoa da equipe.",
        "es": " El resto pasa a una persona del equipo.",
        "en": " The rest goes to a person on the team.",
    }
    handoff = {
        "pt": HANDOFF,
        "es": "Voy a llamar a una persona del equipo para ocuparse de esto.",
        "en": "I will call someone from the team to take care of this.",
    }
    for language in ("pt", "es", "en"):
        saved, person = confirmation_for_saved(
            saved_proposals=2,
            saved_follow_up=False,
            asked_proposals=2,
            asked_follow_up=False,
            language=language,
        )
        assert saved == ack[language]
        assert person is False
        assert "etapa" not in saved.casefold()
        assert "stage" not in saved.casefold()

        follow_only, follow_person = confirmation_for_saved(
            saved_proposals=0,
            saved_follow_up=True,
            asked_proposals=0,
            asked_follow_up=True,
            language=language,
        )
        assert follow_only == follow[language]
        assert follow_person is False

        together, together_person = confirmation_for_saved(
            saved_proposals=1,
            saved_follow_up=True,
            asked_proposals=1,
            asked_follow_up=True,
            language=language,
        )
        assert together == both[language]
        assert together_person is False

        partial, partial_person = confirmation_for_saved(
            saved_proposals=1,
            saved_follow_up=False,
            asked_proposals=2,
            asked_follow_up=False,
            language=language,
        )
        assert partial == ack[language] + rest[language]
        assert partial_person is True
        assert follow[language] not in partial

        follow_kept, follow_kept_person = confirmation_for_saved(
            saved_proposals=0,
            saved_follow_up=True,
            asked_proposals=1,
            asked_follow_up=True,
            language=language,
        )
        assert follow_kept == follow[language] + rest[language]
        assert follow_kept_person is True
        assert ack[language] not in follow_kept

        nothing, nothing_person = confirmation_for_saved(
            saved_proposals=0,
            saved_follow_up=False,
            asked_proposals=1,
            asked_follow_up=True,
            language=language,
        )
        assert nothing == handoff[language]
        assert nothing_person is True
        assert rest[language] not in nothing


def test_a_named_write_with_no_draft_drops_the_model_text():
    body = "qual a garantia"
    reply = "A garantia é de 25 anos. registrei"
    for named, saved_follow, asked_follow in (
        ("change", False, False),
        ("follow_up", False, True),
    ):
        plan = plan_from_agent(
            AgentResult(
                intent="support",
                reply=reply,
                source_chunk_ids=(6,),
                customer_request=named,
            ),
            open_deal=None,
            messages=_message(body),
            stages=_stages(),
            conversation_id=4,
        )
        assert plan.compose_after_save is True
        assert plan.outbound is None
        sentence, person = confirmation_for_saved(
            saved_proposals=0,
            saved_follow_up=saved_follow,
            asked_proposals=plan.asked_proposals,
            asked_follow_up=plan.asked_follow_up,
            language="pt",
        )
        assert sentence == HANDOFF
        assert person is True
        assert reply not in sentence
        assert plan.asked_follow_up is asked_follow
    kept = plan_from_agent(
        AgentResult(intent="support", reply=reply, source_chunk_ids=(6,), customer_request="none"),
        open_deal=None,
        messages=_message(body),
        stages=_stages(),
        conversation_id=4,
    )
    assert kept.compose_after_save is False
    assert kept.outbound is not None
    assert kept.outbound.body == reply
    missing = plan_from_agent(
        AgentResult(intent="support", reply=reply, source_chunk_ids=(6,), customer_request=None),
        open_deal=None,
        messages=_message(body),
        stages=_stages(),
        conversation_id=4,
    )
    assert missing.compose_after_save is True
    assert missing.outbound is None
    assert missing.handoff_after_send is True
    sentence, person = confirmation_for_saved(
        saved_proposals=0,
        saved_follow_up=False,
        asked_proposals=missing.asked_proposals,
        asked_follow_up=missing.asked_follow_up,
        language="pt",
    )
    assert sentence == HANDOFF
    assert person is True
    assert reply not in sentence


def test_queue_keeps_one_conversation_in_order():
    t0 = NOW - timedelta(seconds=5)
    messages = {
        1: MsgView(1, 10),
        2: MsgView(2, 10),
        3: MsgView(3, 20),
    }
    jobs = [
        JobView(1, "process_inbound", 1, "queued", t0),
        JobView(2, "process_inbound", 2, "queued", t0),
        JobView(3, "process_inbound", 3, "queued", t0),
    ]
    assert [job.id for job in runnable(jobs, messages, NOW)] == [1, 3]

    jobs[0] = JobView(1, "process_inbound", 1, "running", t0)
    assert [job.id for job in runnable(jobs, messages, NOW)] == [3]

    waiting = [
        JobView(1, "process_inbound", 1, "queued", NOW + timedelta(minutes=5)),
        JobView(2, "process_inbound", 2, "queued", t0),
    ]
    assert runnable(waiting, messages, NOW) == []

    done = [
        JobView(1, "process_inbound", 1, "done", t0),
        JobView(4, "send_message", 2, "dead", t0),
        JobView(2, "process_inbound", 2, "queued", t0),
    ]
    assert [job.id for job in runnable(done, messages, NOW)] == [2]


def test_stuck_send_dies_and_stuck_inbound_returns_until_the_cap():
    assert sweep_outcome("process_inbound", 1, 3) == "requeue"
    assert sweep_outcome("process_inbound", 3, 3) == "handoff"
    assert sweep_outcome("send_message", 1, 3) == "dead"
    assert lock_expired(NOW - timedelta(minutes=2), NOW, timedelta(minutes=2)) is False
    assert lock_expired(NOW - timedelta(minutes=2, seconds=1), NOW, timedelta(minutes=2)) is True
    assert "SKIP LOCKED" in CLAIM_SQL
    assert "FOR UPDATE OF j" in CLAIM_SQL
    assert "ORDER BY m.id, j.id" in CLAIM_SQL


def test_handoff_mark_survives_a_retry_note():
    assert handoff_marked("after_send=handoff")
    assert handoff_marked("after_send=handoff network")
    assert keep_handoff_mark("after_send=handoff", "network") == "after_send=handoff network"
    assert keep_handoff_mark(None, "network") == "network"


def test_deal_title_uses_the_first_line():
    assert deal_title("   \nquero painéis solares no telhado\nmais") == "quero painéis solares no telhado"
    assert deal_title("   ") == "New deal"
    assert len(deal_title("a" * 200)) == 80
