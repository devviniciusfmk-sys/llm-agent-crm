"""Regressions carried from e64158e. The agent must not see these decisions."""
import pytest

from app.rules import fixed_rule
from tests.inbound.rule_examples import (
    AMBIGUOUS_STOP_PT,
    NEGATED_STOP_PT,
    OPT_OUT_PT,
    REQUEST_PERSON_PT,
)

OPT_OUT = [
    "para!",
    "para com isso",
    "chega de mensagem",
    "cancela",
    "cancela minha inscrição",
    "me remove da lista",
    "remove meu número",
    "me tira da lista",
    "me tira dessa lista",
    "por favor, me tire desta lista de avisos",
    "me exclua dessa lista de ofertas",
    "tira meu número daí",
    "sai da minha conversa",
    "me exclui da lista",
    "não me mande mais nada",
    "não quero receber mais nada de vocês",
    OPT_OUT_PT,
    "PARAR!!",
    "parar, por favor",
    "parar por favor",
    "pare",
    "stop",
    "stop please",
    "please stop",
    "quero sair",
    "quero me descadastrar",
    "eu quero me descadastrar",
    "gostaria de me descadastrar",
    "quero parar de receber",
    "pode parar de me mandar mensagem",
    "pare de mandar mensagens",
    "para de me mandar mensagem",
    "não me mande mais mensagens",
    "não quero mais receber mensagens",
    "sair da lista",
    "remover meu número",
    "cancelar inscrição",
    "quero cancelar minha inscrição",
    "se não parar de mandar mensagem, vou denunciar",
    "pare de me mandar mensagem",
    "parem de me enviar mensagem",
    "cancelar",
    "parar, obrigado",
    "parar 🙏",
    "parar agora",
    "pode parar",
    "stop now",
    "stop sending me messages",
    "quero sair dessa lista",
    "quero me remover da lista",
    "descadastrar meu número",
    "quero parar de receber essas mensagens",
    "quero parar de receber isso",
    "parar de enviar, por favor",
]

HANDOFF = [
    REQUEST_PERSON_PT,
    AMBIGUOUS_STOP_PT,
    "vocês conseguem tirar ou remover contato inativo?",
    "posso remover o contato antigo da agenda?",
    "quero parar de mandar mensagem uma por uma",
    "queria parar de enviar mensagens individualmente para cada cliente",
    "como faço para remover contato duplicado no CRM?",
    "dá para remover o contato depois de importar?",
    "quero parar de enviar mensagens uma a uma",
    "Talvez seja melhor parar por enquanto, quanto custa?",
    "quero parar de mandar mensagens na mão, vocês automatizam?",
    "tem como o sistema parar de enviar mensagem fora do horário?",
    "[audio]",
    "[image]",
    "[sticker]",
]

LEAVE_TO_AGENT = [
    "quanto custa para minha empresa?",
    "quanto sai o plano?",
    "me tira uma dúvida?",
    "para que serve o sistema?",
    "oi",
    "olá, bom dia",
    "quero cancelar meu pedido",
    "vou cancelar o boleto e pagar no pix",
    "vou sair de casa, já volto",
    "vou parar no posto e já te chamo",
    "quero parar de perder vendas, quanto custa?",
    "preciso sair agora",
    "dúvida sobre o preço",
    "tenho uma dúvida sobre o preço",
    "não quero me descadastrar, quero comprar",
    "não quero cancelar, quero comprar",
    NEGATED_STOP_PT,
    "preciso sair agora, falamos depois",
    "como remover um item?",
    "quanto custa o plano?",
    "",
]


@pytest.mark.parametrize("text", OPT_OUT)
def test_clear_exit_is_opt_out(text):
    assert fixed_rule(text) == "opt_out"


@pytest.mark.parametrize("text", HANDOFF)
def test_ambiguous_stop_or_attendant_calls_a_person(text):
    assert fixed_rule(text) == "human_handoff"


@pytest.mark.parametrize("text", LEAVE_TO_AGENT)
def test_ordinary_and_commercial_text_stays_with_the_agent(text):
    assert fixed_rule(text) is None
