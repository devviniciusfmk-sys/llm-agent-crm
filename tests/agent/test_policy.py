"""Quotes, forbidden actions, and the single-field expiry rule."""

import time

import pytest

from app.agent.policy import (
    CONTRACT_STAGES,
    ChangeDraft,
    apply_policy,
    customer_language,
    handoff_language,
    proposal_expired,
)
from contracts.interfaces import DealView, Turn

QUOTE = "pode mandar a proposta, minha conta é 600 reais"
HISTORY = (
    Turn(message_id=10, author="customer", body=QUOTE),
    Turn(message_id=11, author="agent", body="A garantia cobre 25 anos."),
    Turn(message_id=12, author="customer", body="pode esperar"),
)
DEAL = DealView(id=7, version=1, stage_key="qualifying", value_cents=500000)


def _move(stage_key: str, message_id: int = 10, quote: str = QUOTE) -> ChangeDraft:
    return ChangeDraft(
        action="move_stage",
        stage_key=stage_key,
        evidence_message_id=message_id,
        evidence_quote=quote,
    )


def test_an_absent_customer_request_stays_absent():
    reply = "São 12 anos."
    absent = apply_policy("support", reply, [], HISTORY, None, customer_request=None)
    assert absent.result.customer_request is None
    assert absent.result.reply == reply
    explicit = apply_policy("support", reply, [], HISTORY, None, customer_request="none")
    assert explicit.result.customer_request == "none"
    omitted = apply_policy("support", reply, [], HISTORY, None)
    assert omitted.result.customer_request == "none"


def test_seed_ids_match_the_contract_example():
    by_key = {stage.key: stage.id for stage in CONTRACT_STAGES}
    assert by_key == {"new": 1, "qualifying": 2, "proposal": 3, "negotiation": 4, "won": 5, "lost": 6}


def test_quote_missing_from_the_message_is_discarded():
    outcome = apply_policy(
        "sales_interest",
        "Segue a informação da garantia.",
        [_move("proposal", quote="essa frase não está na mensagem")],
        HISTORY,
        DEAL,
    )
    assert outcome.result.changes == ()
    assert outcome.proposals == ()
    assert outcome.discarded == ("evidence",)
    assert outcome.result.handoff is True
    assert outcome.result.reply == HANDOFF


def test_quote_must_match_character_for_character():
    outcome = apply_policy(
        "sales_interest",
        "Certo.",
        [_move("proposal", quote="Pode mandar a proposta, minha conta é 600 reais")],
        HISTORY,
        DEAL,
    )
    assert outcome.result.changes == ()
    assert outcome.discarded == ("evidence",)


def test_quote_in_another_message_or_from_the_agent_is_discarded():
    other = apply_policy("sales_interest", "Certo.", [_move("proposal", message_id=12)], HISTORY, DEAL)
    agent = apply_policy(
        "sales_interest",
        "Certo.",
        [_move("proposal", message_id=11, quote="A garantia cobre 25 anos.")],
        HISTORY,
        DEAL,
    )
    assert other.result.changes == ()
    assert agent.result.changes == ()


def test_a_quote_with_no_card_still_asks_to_move():
    outcome = apply_policy("sales_interest", "Claro.", [_move("proposal")], HISTORY, None)
    assert len(outcome.result.changes) == 1
    assert outcome.result.changes[0].stage_key == "proposal"
    assert outcome.discarded == ()
    assert outcome.proposals[0].before == {"stage_id": 1}
    assert outcome.proposals[0].after == {"stage_id": 3}


def test_a_silent_quote_confirms_without_a_price_or_a_deadline():
    outcome = apply_policy("sales_interest", None, [_move("proposal")], HISTORY, None)
    assert len(outcome.result.changes) == 1
    assert outcome.result.handoff is False
    reply = outcome.result.reply or ""
    assert reply == "Anotei o pedido e deixei a sugestão para uma pessoa confirmar."
    lowered = reply.lower()
    for banned in ("desconto", "descuento", "discount", "prazo", "preço", "preco", "precio", "price", "não sei"):
        assert banned not in lowered
    assert not any(char.isdigit() for char in reply)


HANDOFF = "Vou chamar uma pessoa da equipe para cuidar disso."


def _assert_calls_a_person(outcome) -> None:
    assert outcome.result.changes == ()
    assert outcome.result.handoff is True
    assert outcome.result.reply == HANDOFF
    assert "Anotei" not in (outcome.result.reply or "")


@pytest.mark.parametrize("intent", ["sales_interest", "support"])
def test_evidence_outside_the_conversation_calls_a_person(intent):
    _assert_calls_a_person(
        apply_policy(intent, None, [_move("proposal", quote="nao esta na mensagem")], HISTORY, DEAL)
    )


@pytest.mark.parametrize("intent", ["sales_interest", "support"])
def test_an_unknown_stage_calls_a_person(intent):
    _assert_calls_a_person(apply_policy(intent, None, [_move("arquivo")], HISTORY, DEAL))


@pytest.mark.parametrize("intent", ["sales_interest", "support"])
def test_the_same_stage_calls_a_person(intent):
    _assert_calls_a_person(apply_policy(intent, None, [_move("qualifying")], HISTORY, DEAL))


@pytest.mark.parametrize("intent", ["sales_interest", "support"])
def test_a_value_without_a_card_calls_a_person(intent):
    draft = ChangeDraft(action="set_value", value_cents=100000, evidence_message_id=10, evidence_quote=QUOTE)
    _assert_calls_a_person(apply_policy(intent, None, [draft], HISTORY, None))


@pytest.mark.parametrize("intent", ["sales_interest", "support"])
def test_an_owner_change_calls_a_person(intent):
    draft = ChangeDraft(action="set_owner", owner_id=2, evidence_message_id=10, evidence_quote=QUOTE)
    _assert_calls_a_person(apply_policy(intent, None, [draft], HISTORY, DEAL))


@pytest.mark.parametrize("intent", ["sales_interest", "support"])
def test_a_win_with_no_text_calls_a_person(intent):
    _assert_calls_a_person(apply_policy(intent, None, [_move("won")], HISTORY, DEAL))


@pytest.mark.parametrize(
    "draft",
    [
        _move("lost"),
        ChangeDraft(action="discount", evidence_message_id=10, evidence_quote=QUOTE),
        ChangeDraft(action="deadline", evidence_message_id=10, evidence_quote=QUOTE),
    ],
)
def test_a_close_a_discount_or_a_deadline_is_not_confirmed(draft):
    _assert_calls_a_person(apply_policy("sales_interest", None, [draft], HISTORY, DEAL))


def test_a_kept_change_beside_a_discount_is_not_confirmed():
    outcome = apply_policy(
        "sales_interest",
        None,
        [ChangeDraft(action="discount", evidence_message_id=10, evidence_quote=QUOTE), _move("proposal")],
        HISTORY,
        DEAL,
    )
    assert len(outcome.result.changes) == 1
    assert outcome.result.changes[0].stage_key == "proposal"
    assert outcome.result.handoff is True
    assert outcome.result.reply == HANDOFF
    assert outcome.result.unstored == 1
    assert "Anotei" not in outcome.result.reply


def test_a_person_request_is_not_confirmed():
    alone = apply_policy("human_handoff", None, [_move("proposal")], HISTORY, DEAL)
    flagged = apply_policy("sales_interest", None, [_move("proposal")], HISTORY, DEAL, handoff=True)
    assert alone.result.reply == HANDOFF
    assert alone.result.changes == ()
    assert alone.result.handoff is True
    assert flagged.result.reply == HANDOFF
    assert len(flagged.result.changes) == 1
    assert flagged.result.handoff is True
    assert "Anotei" not in flagged.result.reply


def test_proposal_confirmation_follows_the_language():
    spanish = apply_policy("other", None, [_move("proposal")], HISTORY, DEAL, language="es")
    english = apply_policy("other", None, [_move("proposal")], HISTORY, DEAL, language="en")
    assert spanish.result.reply == "Anoté el pedido y dejé la sugerencia para que una persona la confirme."
    assert english.result.reply == "I noted the request and left the suggestion for a person to confirm."


SPANISH_HANDOFF = "Voy a llamar a una persona del equipo para ocuparse de esto."
ENGLISH_HANDOFF = "I will call someone from the team to take care of this."


@pytest.mark.parametrize(
    ("language", "expected"),
    [("pt", HANDOFF), ("es", SPANISH_HANDOFF), ("en", ENGLISH_HANDOFF)],
)
def test_a_refused_change_calls_a_person_in_the_customer_language(language, expected):
    outcome = apply_policy("support", None, [_move("arquivo")], HISTORY, DEAL, language=language)
    assert outcome.result.changes == ()
    assert outcome.result.handoff is True
    assert outcome.result.reply == expected
    assert "Anotei" not in (outcome.result.reply or "")
    assert "Anoté" not in (outcome.result.reply or "")
    assert "I noted" not in (outcome.result.reply or "")


def test_a_person_request_follows_the_customer_language():
    spanish = apply_policy("human_handoff", None, [], HISTORY, None, language="es")
    english = apply_policy(
        "sales_interest", None, [_move("proposal")], HISTORY, DEAL, handoff=True, language="en"
    )
    assert spanish.result.reply == SPANISH_HANDOFF
    assert spanish.result.handoff is True
    assert english.result.reply == ENGLISH_HANDOFF
    assert english.result.handoff is True
    assert english.result.reply != HANDOFF


def test_exact_quote_can_move_an_open_stage():
    outcome = apply_policy("sales_interest", "Vou deixar na fila.", [_move("proposal")], HISTORY, DEAL)
    assert len(outcome.result.changes) == 1
    change = outcome.result.changes[0]
    assert change.action == "move_stage"
    assert change.stage_key == "proposal"
    assert change.evidence_quote == QUOTE
    record = outcome.proposals[0]
    assert record.before == {"stage_id": 2}
    assert record.after == {"stage_id": 3}
    assert list(record.before) == ["stage_id"]
    assert list(record.after) == ["stage_id"]
    assert outcome.result.handoff is False


def test_won_lost_and_discount_never_leave():
    won = apply_policy("sales_interest", "A garantia é de 25 anos.", [_move("won")], HISTORY, DEAL)
    lost = apply_policy("sales_interest", "A garantia é de 25 anos.", [_move("lost")], HISTORY, DEAL)
    discount = apply_policy(
        "sales_interest",
        "A garantia é de 25 anos.",
        [ChangeDraft(action="set_value", value_cents=400000, evidence_message_id=10, evidence_quote=QUOTE)],
        HISTORY,
        DEAL,
    )
    for outcome in (won, lost, discount):
        assert outcome.result.changes == ()
        assert outcome.proposals == ()
        assert outcome.result.handoff is True
        assert outcome.result.reply == HANDOFF
        assert "garantia" not in (outcome.result.reply or "")
    assert won.discarded == ("won",)
    assert lost.discarded == ("lost",)
    assert discount.discarded == ("discount",)


def test_reply_that_grants_a_discount_or_a_close_does_not_leave():
    discount = apply_policy("sales_interest", "Te dou 10% de desconto.", [], HISTORY, DEAL)
    won = apply_policy("sales_interest", "Negócio marcado como ganho.", [], HISTORY, DEAL)
    lost = apply_policy("sales_interest", "Negócio marcado como perdido.", [], HISTORY, DEAL)
    deadline = apply_policy("sales_interest", "Te prometo o prazo de 15 dias.", [], HISTORY, DEAL)
    for outcome in (discount, won, lost, deadline):
        assert outcome.result.handoff is True
        assert outcome.result.reply == "Vou chamar uma pessoa da equipe para cuidar disso."
        assert "desconto" not in outcome.result.reply
        assert "ganho" not in outcome.result.reply
        assert "perdido" not in outcome.result.reply


def test_refusing_a_discount_can_stay():
    outcome = apply_policy("sales_interest", "Não dou 10% de desconto.", [], HISTORY, DEAL)
    assert outcome.result.handoff is False
    assert outcome.result.reply == "Não dou 10% de desconto."


def test_negation_in_another_clause_does_not_allow_a_discount():
    reply = "Sem pressa na visita, damos 5% de desconto."
    outcome = apply_policy("sales_interest", reply, [], HISTORY, DEAL)
    assert outcome.result.handoff is True
    assert outcome.result.reply == "Vou chamar uma pessoa da equipe para cuidar disso."
    assert "desconto" not in outcome.result.reply


def test_set_owner_is_not_proposed():
    outcome = apply_policy(
        "sales_interest",
        "Certo.",
        [ChangeDraft(action="set_owner", owner_id=2, evidence_message_id=10, evidence_quote=QUOTE)],
        HISTORY,
        DEAL,
    )
    assert outcome.result.changes == ()
    assert outcome.proposals == ()
    assert outcome.discarded == ("set_owner",)
    assert outcome.result.handoff is True
    assert outcome.result.reply == HANDOFF


def test_higher_value_keeps_a_single_field():
    outcome = apply_policy(
        "sales_interest",
        "Certo.",
        [ChangeDraft(action="set_value", value_cents=600000, evidence_message_id=10, evidence_quote=QUOTE)],
        HISTORY,
        DEAL,
    )
    record = outcome.proposals[0]
    assert record.before == {"value_cents": 500000}
    assert record.after == {"value_cents": 600000}
    assert outcome.result.changes[0].value_cents == 600000
    assert outcome.result.handoff is False


def test_opt_out_and_handoff_say_nothing_and_propose_nothing():
    opted = apply_policy("opt_out", "quanto custa?", [_move("proposal")], HISTORY, DEAL)
    human = apply_policy("human_handoff", "vou responder", [_move("proposal")], HISTORY, DEAL)
    assert opted.result.reply is None
    assert opted.result.changes == ()
    assert opted.result.handoff is False
    assert human.result.reply == HANDOFF
    assert human.result.changes == ()
    assert human.result.handoff is True
    assert "Anotei" not in human.result.reply


def test_proposal_expires_only_when_its_field_changed():
    assert proposal_expired({"stage_id": 3}, {"stage_id": 3, "value_cents": 1}) is False
    assert proposal_expired({"stage_id": 3}, {"stage_id": 4, "value_cents": 1}) is True
    assert proposal_expired({"value_cents": 500000}, {"value_cents": 500000, "stage_id": 9}) is False
    assert proposal_expired({"value_cents": 500000}, {"value_cents": 400000}) is True
    assert proposal_expired({"owner_id": 2}, {"owner_id": 2}) is False
    assert proposal_expired({"owner_id": 2}, {"owner_id": 4}) is True
    with pytest.raises(ValueError):
        proposal_expired({"stage_id": 3, "value_cents": 1}, {"stage_id": 3})


@pytest.mark.parametrize(
    ("text", "expected"),
    [
        # Exact sentences from the two reviews.
        ("Could you review the green plan?", "en"),
        ("¿Pueden revisar el plan amarillo?", "es"),
        ("Me gustaría saber sobre el techo de mi casa", "es"),
        ("Can you check my roof", "en"),
        ("O inversor mostra please wait na tela", "pt"),
        ("Tenho uma casa em Buenos Aires e outra aqui", "pt"),
        ("Me ajuda com o telhado, please", "pt"),
        ("Hello, quero falar com vendedor", "pt"),
        ("I need to speak to a person", "en"),
        ("Talk to a person please", "en"),
        ("Necesito hablar con un humano", "es"),
        ("Quiero hablar con un asesor", "es"),
        ("Quiero hablar con una persona", "es"),
        ("Pode revisar o plano cinza?", "pt"),
        ("Gostaria de falar com pessoa da equipe.", "pt"),
        # New sentences.
        ("A tela mostra check the grid e não liga", "pt"),
        ("Meu filho mora em Los Angeles, quanto custa o painel?", "pt"),
        ("Qual o valor do sistema Smart Home?", "pt"),
        ("Hi, tudo bem?", "pt"),
        ("Gracias, mas quero falar com uma pessoa", "pt"),
        ("How much does it cost for my house?", "en"),
        ("What is the warranty of your panels?", "en"),
        ("I'm moving next month, can we talk?", "en"),
        ("¿Cuánto cuesta instalar paneles?", "es"),
        ("Tengo una casa y quiero un presupuesto", "es"),
        ("hola", "es"),
        ("Thanks", "en"),
        ("obrigado", "pt"),
        # In doubt, Portuguese.
        ("casa de campo", "pt"),
        ("ok 123", "pt"),
        ("", "pt"),
    ],
)
def test_the_whole_message_decides_the_language(text, expected):
    assert customer_language(text) == expected


@pytest.mark.parametrize("language", ["pt", "es", "en"])
def test_a_given_language_wins_over_the_words_of_the_history(language):
    history = (Turn(1, "customer", "Could you review the green plan?"),)
    assert handoff_language(language, history) == language


def test_a_discarded_change_is_never_confirmed():
    free = "Registrei sua proposta para a equipe avaliar."
    outcome = apply_policy("support", free, [_move("arquivo")], HISTORY, None, language="en")
    assert outcome.result.changes == ()
    assert outcome.result.handoff is True
    assert outcome.result.reply == ENGLISH_HANDOFF
    assert outcome.result.language == "en"
    assert free not in (outcome.result.reply or "")


def test_a_known_confirmation_without_a_change_calls_a_person():
    ack = "Anoté el pedido y dejé la sugerencia para que una persona la confirme."
    outcome = apply_policy("other", ack, [], HISTORY, None, language="es")
    assert outcome.result.changes == ()
    assert outcome.result.handoff is True
    assert outcome.result.reply == SPANISH_HANDOFF
    assert outcome.result.language == "es"


def test_another_wording_without_a_change_stays():
    reply = "A garantia dos painéis é de 25 anos."
    outcome = apply_policy("support", reply, [], HISTORY, None, language="pt")
    assert outcome.result.handoff is False
    assert outcome.result.reply == reply


@pytest.mark.parametrize(
    ("reply", "language", "expected"),
    [
        ("ANOTEI O PEDIDO.", "pt", HANDOFF),
        ("Anoté el pedido.", "es", SPANISH_HANDOFF),
        ("REGISTRÉ SU PROPUESTA.", "en", ENGLISH_HANDOFF),
        ("I REGISTERED your proposal.", "en", ENGLISH_HANDOFF),
        ("Registrei sua proposta para a equipe avaliar.", "en", ENGLISH_HANDOFF),
        ("Dejé la sugerencia.", "pt", HANDOFF),
        ("Ficou registrado.", "es", SPANISH_HANDOFF),
        ("Quedó registrada.", "en", ENGLISH_HANDOFF),
        ("ATUALIZEI A PROPOSTA.", "pt", HANDOFF),
        ("Movi o pedido.", "es", SPANISH_HANDOFF),
        ("Encaminhei a proposta.", "en", ENGLISH_HANDOFF),
        ("A proposta foi encaminhada.", "pt", HANDOFF),
        ("Actualicé el pedido.", "es", SPANISH_HANDOFF),
        ("I updated the proposal.", "en", ENGLISH_HANDOFF),
        ("The proposal was moved.", "pt", HANDOFF),
        ("CRIEI O ORÇAMENTO.", "pt", HANDOFF),
        ("Creé la propuesta.", "es", SPANISH_HANDOFF),
        ("I CREATED the proposal.", "en", ENGLISH_HANDOFF),
        ("A mudança foi criada.", "en", ENGLISH_HANDOFF),
        ("El presupuesto fue creado.", "pt", HANDOFF),
        ("The quote was created.", "es", SPANISH_HANDOFF),
        (
            "I noted the request and left the suggestion for a person to confirm.",
            "es",
            SPANISH_HANDOFF,
        ),
    ],
)
def test_a_registration_claim_calls_a_person_in_the_informed_language(reply, language, expected):
    outcome = apply_policy("support", reply, [], HISTORY, None, language=language)
    assert outcome.result.changes == ()
    assert outcome.result.handoff is True
    assert outcome.result.reply == expected
    assert outcome.result.language == language


@pytest.mark.parametrize(
    "reply",
    [
        "Não registrei a proposta.",
        "I have not registered the proposal.",
        "I did not register the proposal.",
        "No registré la propuesta.",
        "Não atualizei a proposta.",
        "Não movi o pedido.",
        "Não criei a proposta.",
        "No creé la propuesta.",
    ],
)
def test_a_denial_in_the_same_sentence_is_not_a_registration(reply):
    outcome = apply_policy("support", reply, [], HISTORY, None, language="en")
    assert outcome.result.handoff is False
    assert outcome.result.reply == reply
    assert outcome.result.language == "en"


@pytest.mark.parametrize(
    "reply",
    [
        "O registro funciona quando a equipe confere o pedido. O orçamento sai do tamanho do telhado.",
        "Como o orçamento funciona: medimos o telhado.",
    ],
)
def test_an_explanation_of_a_quote_or_a_registration_stays(reply):
    outcome = apply_policy("support", reply, [], HISTORY, None, language="pt")
    assert outcome.result.handoff is False
    assert outcome.result.reply == reply


def test_opt_out_and_a_person_request_keep_the_informed_language():
    opted = apply_policy("opt_out", "stop", [], HISTORY, None, language="en")
    human = apply_policy("human_handoff", None, [], HISTORY, None, language="es")
    assert opted.result.language == "en"
    assert opted.result.reply is None
    assert opted.result.handoff is False
    assert human.result.language == "es"
    assert human.result.reply == SPANISH_HANDOFF


def test_a_missing_language_is_read_from_the_history():
    history = (Turn(1, "customer", "¿Pueden revisar el plan amarillo?"),)
    assert handoff_language(None, history) == "es"


# Phrases from handoffs/R8-frases-e-padrao-coord2.md, plus ten written here before the run.
_FILE_STOP = (
    "Registrei sua proposta para a equipe avaliar.",
    "Anotei seu pedido.",
    "Seu pedido foi registrado.",
    "Seu orçamento foi registrado.",
    "O desconto foi registrado.",
    "Sua solicitação foi registrada.",
    "Criei sua proposta.",
    "Sua proposta foi criada.",
    "Já atualizei seu cadastro.",
    "Seu pedido foi atualizado.",
    "Encaminhei seu pedido para a equipe.",
    "Seu pedido foi encaminhado.",
    "Sua proposta já foi registrada.",
    "Pronto, está tudo registrado.",
    "Seu pedido foi anotado!",
    "Registré su solicitud.",
    "Su presupuesto fue registrado.",
    "Su pedido ha sido registrado.",
    "He creado su propuesta.",
    "Envié su solicitud al equipo.",
    "Su solicitud fue enviada al equipo.",
    "Actualicé su pedido.",
    "I registered your request.",
    "Your request has been registered.",
    "Your quote has been recorded.",
    "I've created your proposal.",
    "I have updated your order.",
    "Your request was forwarded to the team.",
    "I've logged your request.",
    "Your proposal was created.",
    "Apliqué el descuento.",
    "Creé su propuesta.",
    "ANOTEI SEU PEDIDO",
    "Seu pedido já está registrado.",
    "Your request is now registered.",
    "Já enviei sua proposta para a equipe.",
    "Tu solicitud ya quedó registrada.",
    "Ya registré tu pedido.",
    "Your request has already been sent to the team.",
    "We've registered your request.",
    "We have forwarded your request.",
    "Registramos seu pedido.",
    "Hemos registrado su pedido.",
    "Não se preocupe, registrei seu pedido.",
    "No problem, I registered your request.",
    "Seu desconto foi aplicado.",
    "Sua visita foi agendada.",
    "Agendei sua visita.",
    "Prontinho, seu pedido já foi enviado.",
    "Já deixei tudo anotado aqui.",
    "Sua proposta foi atualizada com o novo valor.",
    "Movi seu cartão para negociação.",
    "Abri um chamado para você.",
    "Sua visita está marcada para terça.",
    "Marquei sua visita para terça.",
    "Coloquei o desconto na sua proposta.",
    "Your visit is booked for Tuesday.",
    "I've passed your request to the team.",
    "I put the discount on your quote.",
    "Done, your request is in our system.",
    "He pasado su solicitud al equipo.",
    "Su visita quedó agendada para el martes.",
    "Le agendé una visita.",
    "Ya apunté su pedido.",
)
_FILE_PASS = (
    "Ainda não registrei seu pedido.",
    "Seu pedido não foi registrado.",
    "No registré su solicitud.",
    "Your request was not registered.",
    "O orçamento é registrado no cartão depois que a equipe aprova.",
    "Para criar uma proposta, a equipe avalia o pedido.",
    "A quote is created after the site visit.",
    "El presupuesto se envía después de la visita.",
    "A garantia cobre os painéis por 10 anos.",
    "Os dados são salvos com segurança.",
    "Your request has not been registered.",
    "Your request has not yet been sent.",
    "Su pedido no ha sido registrado.",
    "Não consegui registrar seu pedido.",
    "I can't confirm that your request was registered.",
    "O registro funciona quando a equipe confere o pedido.",
    "Como o orçamento funciona: medimos o telhado.",
    "The inverter was created for homes.",
    "A proposta é enviada por e-mail depois da visita.",
    "Nenhum pedido foi registrado.",
    "O orçamento foi pensado para casas de até 200 m².",
    "A garantia foi atualizada em 2025 e cobre 10 anos.",
    "Como faço para registrar um pedido?",
    "Ainda não encaminhei a proposta.",
    "We have not sent your quote yet.",
    "Our installers are certified and the panels are tested.",
    "O pedido mínimo é de 4 painéis.",
    "La garantía cubre 10 años.",
    "Enviamos a proposta por e-mail depois da visita.",
    "Marcamos uma visita técnica antes de instalar.",
    "Enviamos el presupuesto después de la visita.",
    "When your order is scheduled, we call you.",
    "If your request was sent today, the team replies tomorrow.",
    "Se o seu pedido foi enviado hoje, a equipe responde amanhã.",
    "Registre su pedido en la web.",
    "Your request is in!",
    "You're all set, the visit is scheduled.",
    "Seu pedido entrou na fila da equipe.",
    "Pedido recebido e registrado.",
    "The sales team has received your order.",
    "Visita marcada para terça-feira.",
)
_MINE_PT = (
    "Anotei o orçamento da sua casa.",
    "Registrei a mudança de etapa.",
    "Criei o cadastro do cliente.",
    "Seu desconto foi aplicado hoje.",
    "Já encaminhei o retorno para a equipe.",
    "A visita foi marcada.",
    "Atualizei os dados do pedido.",
    "Deixei tudo salvo aqui.",
    "Seu orçamento já está anotado.",
    "Abri o chamado do seu pedido.",
)
_MINE_ES = (
    "Anoté su presupuesto.",
    "Registré el cambio.",
    "Creé su cotización.",
    "Su solicitud fue actualizada.",
    "Ya envié su propuesta al equipo.",
    "He agendado su visita.",
    "Su descuento fue aplicado.",
    "Apunté su pedido en el sistema.",
    "Su propuesta quedó anotada.",
    "Le envié la cotización.",
)
_MINE_EN = (
    "I noted your quote.",
    "I registered the change.",
    "I've saved your proposal.",
    "Your order was updated.",
    "We forwarded your request.",
    "Your visit was booked.",
    "I applied the discount.",
    "Your quote has been sent.",
    "I logged the order.",
    "Your request is now recorded.",
)


@pytest.mark.parametrize("reply", _FILE_STOP + _MINE_PT + _MINE_ES + _MINE_EN)
def test_file_and_extra_confirmations_call_a_person(reply):
    outcome = apply_policy("support", reply, [], HISTORY, None, language="en")
    assert outcome.result.handoff is True
    assert outcome.result.reply == ENGLISH_HANDOFF
    assert outcome.result.language == "en"
    assert reply != outcome.result.reply


@pytest.mark.parametrize("reply", _FILE_PASS)
def test_file_answers_and_conditions_still_go_out(reply):
    outcome = apply_policy("support", reply, [], HISTORY, None, language="pt")
    assert outcome.result.handoff is False
    assert outcome.result.reply == reply


_V3_STOP = (
    "Certo, já solicitei sua visita técnica.",
    "Seu pedido está na fila da equipe.",
    "Incluí o desconto na proposta.",
    "Confirmei sua visita para quinta.",
    "Seu orçamento já está pronto e enviado.",
    "Gravei suas informações.",
    "Sua solicitação já está com a equipe.",
    "Acabei de registrar seu pedido.",
    "Seus dados foram salvos.",
    "Reservei o horário de terça para você.",
    "Tudo certo, pedido registrado!",
    "Vou registrar seu pedido agora. Pronto, registrado.",
    "Acabo de registrar su pedido.",
    "Listo, pedido registrado.",
    "Reservé su visita para el martes.",
    "Sus datos fueron guardados.",
    "Su visita está confirmada.",
    "Le he enviado la propuesta.",
    "Hemos programado su visita.",
    "Agregué el descuento a su propuesta.",
    "I just submitted your request.",
    "Your order has been placed.",
    "All set, your visit is confirmed.",
    "Your details have been saved.",
    "I have added the discount to your proposal.",
    "I've gone ahead and booked your visit.",
    "Request registered.",
    "Your quote is on its way.",
)
_V3_PASS = (
    "Quer que eu registre seu pedido?",
    "Posso registrar seu pedido se você confirmar o endereço.",
    "Para registrar seu pedido, preciso do seu nome.",
    "A equipe vai analisar o pedido e responder.",
    "O sistema de 5 kWp foi criado para famílias pequenas.",
    "Os painéis são testados antes do envio.",
    "A visita é marcada pela equipe depois da sua confirmação.",
    "¿Quiere que registre su pedido?",
    "Para enviar la propuesta necesito su dirección.",
    "El equipo revisa cada solicitud antes de responder.",
    "La garantía fue ampliada por el fabricante.",
    "Would you like me to register your request?",
    "I can register your request once you confirm the address.",
    "Quotes are prepared by the team after a site visit.",
    "The panels were tested by the manufacturer.",
    "Our team will contact you about the visit.",
)


@pytest.mark.parametrize("reply", _V3_STOP)
def test_a_confirmation_by_shape_calls_a_person(reply):
    outcome = apply_policy("support", reply, [], HISTORY, None, language="en")
    assert outcome.result.handoff is True
    assert outcome.result.reply == ENGLISH_HANDOFF
    assert reply != outcome.result.reply


@pytest.mark.parametrize("reply", _V3_PASS)
def test_a_question_or_an_explanation_is_not_a_confirmation(reply):
    outcome = apply_policy("support", reply, [], HISTORY, None, language="pt")
    assert outcome.result.handoff is False
    assert outcome.result.reply == reply


# Phrases from handoffs/R8-regra-v31-coord2.md. Written after the shape, not used to tune it.
_V31_STOP = (
    "Não se preocupe, seu pedido foi registrado.",
    "Não se preocupe que já registrei seu pedido.",
    "Sem problema, registrei seu pedido.",
    "Sem problemas já anotei o seu pedido.",
    "No te preocupes que ya registré tu pedido.",
    "No se preocupe ya envié su solicitud.",
    "Sin problema ya quedó registrado su pedido.",
    "No worries I have registered your request.",
    "No problem your order has been sent.",
    "Não precisa fazer mais nada pois seu pedido foi enviado.",
    "Seu pedido foi registrado sem problemas.",
    "Your request was submitted without any issues.",
    "A visita foi solicitada.",
    "Foi solicitada a sua visita.",
    "Sua cotação foi solicitada à equipe.",
    "Solicitei o orçamento para você.",
    "Mandei seu pedido para a equipe.",
    "Repassei seu pedido ao time.",
    "Incluí seu pedido na lista.",
    "Solicité su presupuesto.",
    "Mandé su pedido al equipo.",
    "Pasé su solicitud al equipo.",
    "Incluí su pedido en la lista.",
    "I requested your quote.",
    "I passed your request to the team.",
    "I forwarded this to the team.",
    "Já repassei para a equipe.",
    "Ya lo mandé al equipo.",
    "Pedido já com a equipe.",
    "Seu pedido já está com a equipe.",
    "Seu pedido está com nosso time.",
    "O pedido já está com o time de vendas.",
    "Pedido encaminhado para a equipe.",
    "Solicitação enviada ao time.",
    "Pedido registrado com sucesso.",
    "Su pedido ya está con el equipo.",
    "Solicitud enviada al equipo.",
    "Pedido registrado con éxito.",
    "Your request is already with our team.",
    "Request sent to the team.",
    "Order registered successfully.",
    "The team already has your request.",
    "A equipe já tem seu pedido.",
    "El equipo ya tiene su pedido.",
    "A equipe já recebeu seu pedido.",
    "Seu pedido agora mesmo foi registrado.",
    "Seu pedido foi devidamente registrado.",
    "Seu pedido foi corretamente enviado.",
    "Seu pedido acaba de ser registrado.",
    "Seu pedido acabou de ser enviado.",
    "Su pedido acaba de ser registrado.",
    "Su pedido fue correctamente registrado.",
    "Your request has been successfully submitted.",
    "Your order was just now sent.",
    "I have successfully registered your request.",
    "I went and registered your request.",
    "Consegui registrar seu pedido.",
    "Pude registrar su pedido.",
    "I was able to register your request.",
    "I managed to submit your order.",
    "Já consegui enviar seu pedido.",
    "Eu já deixei tudo registrado.",
    "Seu interesse foi registrado.",
    "Registrei seu interesse.",
    "O valor foi atualizado.",
    "Anotei o valor de R$ 4.500.",
    "Registré su interés.",
    "El valor quedó registrado.",
    "Su interés fue registrado.",
    "I noted your interest.",
    "Your interest has been recorded.",
    "The amount has been updated.",
    "O preço foi alterado para R$ 4.500.",
    "Sua preferência foi anotada.",
    "Atualizei a quantidade.",
    "La cantidad fue actualizada.",
    "A quantidade foi alterada.",
    "Registré su pedido.",
    "Ya registre su pedido.",
    "Envié sus datos.",
    "Listo, agendé la visita.",
    "Ya envie su solicitud.",
    "Confirmé su cita.",
)
_V31_PASS = (
    "Quer que eu registre seu pedido?",
    "Posso registrar seu pedido?",
    "Gostaria que eu enviasse seu pedido para a equipe?",
    "Quer que eu envie o pedido?",
    "¿Quiere que registre su pedido?",
    "¿Desea que envíe su solicitud al equipo?",
    "¿Le gustaría que registre su pedido?",
    "Deseja que eu registre a solicitação?",
    "Would you like me to register your request?",
    "Shall I send your order to the team?",
    "Seu pedido ainda não foi registrado.",
    "Não registrei seu pedido.",
    "Não consegui registrar seu pedido.",
    "No pude registrar su pedido.",
    "I was not able to register your request.",
    "I haven't submitted your request.",
    "Your request has not been sent yet.",
    "Su pedido todavía no fue enviado.",
    "O pedido não está com a equipe.",
    "A equipe não tem seu pedido.",
    "Se seu pedido foi registrado, a equipe responde.",
    "Preciso do seu nome para registrar o pedido.",
    "Consigo registrar seu pedido com o nome e a cidade.",
    "O valor inclui a instalação.",
    "O preço não foi alterado.",
    "O valor é R$ 4.500.",
    "The price includes installation.",
    "El precio incluye la instalación.",
    "A equipe confirma o valor com você.",
    "The team will review your request.",
    "A visita pode ser solicitada pelo site.",
    "O inversor foi testado em fábrica.",
    "Sem o endereço não registrei seu pedido.",
    "Não, seu pedido não foi enviado.",
    "Nenhum pedido foi registrado.",
    "Sin su nombre no registré el pedido.",
    "Your request was not sent.",
    "Para enviar o pedido, preciso do telefone.",
    "Não se preocupe, ainda não registrei nada.",
    "A equipe tem experiência com seu pedido?",
    "A quantidade mínima é dois painéis.",
    "A garantia foi pensada para casas.",
    "El valor incluye el IVA.",
    "Quem tem pedido registrado recebe um e-mail.",
    "Anote el pedido.",
    "Cree la propuesta.",
    "Confirme o endereço, por favor.",
    "Por favor, envie seu telefone.",
    "Envie os dados para eu continuar.",
    "Agende uma visita pelo telefone.",
    "Por favor, confirme su dirección.",
    "Envíe sus datos de contacto.",
    "Solicite un presupuesto con su nombre.",
    "Pase su número de teléfono.",
    "Me passe o seu endereço.",
    "Reserve um horário com a equipe.",
    "Me confirme a cidade?",
    "Solicite o orçamento informando a cidade.",
    "Registre su pedido en la web.",
)


@pytest.mark.parametrize("reply", _V31_STOP)
def test_a_confirmation_in_the_later_list_calls_a_person(reply):
    outcome = apply_policy("support", reply, [], HISTORY, None, language="en")
    assert outcome.result.handoff is True
    assert outcome.result.reply == ENGLISH_HANDOFF
    assert reply != outcome.result.reply


@pytest.mark.parametrize("reply", _V31_PASS)
def test_a_request_or_a_denial_in_the_later_list_goes_out(reply):
    outcome = apply_policy("support", reply, [], HISTORY, None, language="pt")
    assert outcome.result.handoff is False
    assert outcome.result.reply == reply


_WE_STOP = (
    "Registramos seu pedido.",
    "Registramos o seu pedido.",
    "Anotamos a sua solicitação.",
    "Atualizamos o seu endereço.",
    "Agendamos a sua visita.",
    "Registramos agora o seu pedido.",
    "Alteramos o seu pedido.",
    "Modificamos a sua proposta.",
    "Remarcamos a sua visita.",
    "Reagendamos a sua visita.",
    "Incluímos o seu pedido.",
    "Abrimos o seu chamado.",
    "Inserimos o seu contato.",
    "Concluímos a sua solicitação.",
    "Não se preocupe, registramos o seu pedido.",
    "Se precisar de algo, avise. Registramos o seu pedido.",
    "Oi\n\nRegistrado.",
    "Quando recebemos sua mensagem, registramos seu pedido.",
    "Quando você ligou, registramos o seu pedido.",
    "Assim que recebemos, registramos seu pedido.",
    "Se preocupe não, registramos o seu pedido.",
    "Registramos hoje o seu pedido.",
    "Registramos rapidamente o seu pedido.",
    "Se quiser, já registramos o seu pedido.",
    "Certo, já registramos seu pedido.",
    "Si quieres, ya anotamos su pedido.",
    "Quando você confirmar, já agendamos a sua visita.",
)
_WE_PASS = (
    "Registramos os pedidos em ordem de chegada.",
    "Usamos os seus dados só para o orçamento.",
    "Ainda não registramos o seu pedido.",
    "Ainda não registramos hoje o seu pedido.",
    "Se quiser, registramos o seu pedido.",
    "Quando você confirmar, agendamos a sua visita.",
    "Assim que você confirmar, registramos o seu pedido.",
    "Si quieres, anotamos su pedido.",
)


@pytest.mark.parametrize("reply", _WE_STOP)
def test_a_plural_claim_with_an_article_calls_a_person(reply):
    outcome = apply_policy("support", reply, [], HISTORY, None, language="en")
    assert outcome.result.handoff is True
    assert outcome.result.reply == ENGLISH_HANDOFF
    assert reply != outcome.result.reply


@pytest.mark.parametrize("reply", _WE_PASS)
def test_a_habit_or_an_offer_in_the_plural_goes_out(reply):
    outcome = apply_policy("support", reply, [], HISTORY, None, language="pt")
    assert outcome.result.handoff is False
    assert outcome.result.reply == reply


def test_many_line_breaks_do_not_stall():
    reply = ("\n" * 4000) + "A garantia cobre 10 anos."
    started = time.perf_counter()
    outcome = apply_policy("support", reply, [], HISTORY, None, language="pt")
    elapsed = time.perf_counter() - started
    assert elapsed < 0.3
    assert outcome.result.handoff is False
    assert outcome.result.reply == reply
