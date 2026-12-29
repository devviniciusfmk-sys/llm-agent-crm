import hashlib
import hmac
import json
import secrets

import pytest
from fastapi.testclient import TestClient

from app import main
from app.queue import enqueue, run_once
from tests.test_queue import FakeDB

client = TestClient(main.app)


def notification(body, provider_id):
    return {"object": "whatsapp_business_account", "entry": [{"changes": [{
        "field": "messages", "value": {
            "contacts": [{"wa_id": "demo", "profile": {"name": "Demo"}}],
            "messages": [{"from": "demo", "id": provider_id, "type": "text", "text": {"body": body}}],
        },
    }]}]}


@pytest.fixture
def signed_post(monkeypatch):
    key = secrets.token_hex()
    monkeypatch.setenv("WHATSAPP_APP_SECRET", key)

    def post(event):
        raw = json.dumps(event).encode()
        mac = hmac.new(key.encode(), raw, hashlib.sha256).hexdigest()
        return client.post("/webhook", content=raw, headers={"X-Hub-Signature-256": "sha256=" + mac})
    return post


def test_handshake(monkeypatch):
    token = secrets.token_hex()
    params = {"hub.mode": "subscribe", "hub.verify_token": token, "hub.challenge": "000123"}
    monkeypatch.setenv("WHATSAPP_VERIFY_TOKEN", token)
    assert client.get("/webhook", params=params).text == "000123"
    params["hub.verify_token"] = "incorrect"
    assert client.get("/webhook", params=params).status_code == 403


@pytest.mark.parametrize("headers", [{}, {"X-Hub-Signature-256": "sha256=" + "0" * 64}])
def test_unsigned_or_invalid_request_is_refused_before_parsing(headers, signed_post):
    assert client.post("/webhook", content=b"invalid", headers=headers).status_code == 401


def test_missing_configuration(monkeypatch):
    monkeypatch.delenv("WHATSAPP_APP_SECRET", raising=False)
    assert client.post("/webhook", content=b"{}").status_code == 503


@pytest.mark.parametrize("first,sales_replies", [
    ("parar", 0), ("quero falar com um atendente", 0),
    ("não quero parar, quero comprar", 1), ("tenho uma dúvida sobre o preço", 1),
])
def test_delivery_replay_and_next_turn(monkeypatch, signed_post, first, sales_replies):
    db = FakeDB()
    monkeypatch.setattr(main, "enqueue", lambda messages: enqueue(messages, conn=db))
    event = notification(first, "wamid.first")
    assert signed_post(event).json() == {"enqueued": 1}
    assert signed_post(event).json() == {"enqueued": 0}
    assert signed_post(notification("quanto custa o plano?", "wamid.second")).json() == {"enqueued": 1}
    assert run_once(conn=db)
    assert run_once(conn=db)
    assert not run_once(conn=db)
    assert all(job["status"] == "done" for job in db.jobs.values())
    replies = [m for m in db.messages.values() if m["direction"] == "outbound"]
    assert len(replies) == 1 + sales_replies
    if sales_replies:
        assert all("demo" in m["body"].lower() for m in replies)
    else:
        assert db.conversations[1]["mode"] == "human"


def test_status_only_is_acknowledged(signed_post):
    event = notification("", "unused")
    event["entry"][0]["changes"][0]["value"] = {"statuses": [{"id": "wamid.demo"}]}
    assert signed_post(event).json() == {"enqueued": 0}


@pytest.mark.parametrize("first,expected", [
    ("para!", "opt_out"),
    ("para com isso", "opt_out"),
    ("chega de mensagem", "opt_out"),
    ("cancela", "opt_out"),
    ("cancela minha inscrição", "opt_out"),
    ("me remove da lista", "opt_out"),
    ("remove meu número", "opt_out"),
    ("me tira da lista", "opt_out"),
    ("me tira dessa lista", "opt_out"),
    ("por favor, me tire desta lista de avisos", "opt_out"),
    ("me exclua dessa lista de ofertas", "opt_out"),
    ("tira meu número daí", "opt_out"),
    ("sai da minha conversa", "opt_out"),
    ("me exclui da lista", "opt_out"),
    ("não me mande mais nada", "opt_out"),
    ("não quero receber mais nada de vocês", "opt_out"),
    ("quanto custa para minha empresa?", "agent"),
    ("quanto sai o plano?", "agent"),
    ("me tira uma dúvida?", "agent"),
    ("para que serve o sistema?", "agent"),
    ("oi", "agent"),
    ("parar", "opt_out"),
    ("PARAR!!", "opt_out"),
    ("parar, por favor", "opt_out"),
    ("parar por favor", "opt_out"),
    ("pare", "opt_out"),
    ("stop", "opt_out"),
    ("stop please", "opt_out"),
    ("please stop", "opt_out"),
    ("quero sair", "opt_out"),
    ("quero me descadastrar", "opt_out"),
    ("eu quero me descadastrar", "opt_out"),
    ("gostaria de me descadastrar", "opt_out"),
    ("quero parar de receber", "opt_out"),
    ("pode parar de me mandar mensagem", "opt_out"),
    ("pare de mandar mensagens", "opt_out"),
    ("para de me mandar mensagem", "opt_out"),
    ("não me mande mais mensagens", "opt_out"),
    ("não quero mais receber mensagens", "opt_out"),
    ("sair da lista", "opt_out"),
    ("remover meu número", "opt_out"),
    ("cancelar inscrição", "opt_out"),
    ("quero cancelar minha inscrição", "opt_out"),
    ("quero cancelar meu pedido", "agent"),
    ("vou cancelar o boleto e pagar no pix", "agent"),
    ("vou sair de casa, já volto", "agent"),
    ("vou parar no posto e já te chamo", "agent"),
    ("quero parar de perder vendas, quanto custa?", "agent"),
    ("preciso sair agora", "agent"),
    ("dúvida sobre o preço", "agent"),
    ("não quero me descadastrar, quero comprar", "agent"),
    ("olá, bom dia", "agent"),
    ("se não parar de mandar mensagem, vou denunciar", "opt_out"),
    ("pare de me mandar mensagem", "opt_out"),
    ("parem de me enviar mensagem", "opt_out"),
    ("cancelar", "opt_out"),
    ("não quero cancelar, quero comprar", "agent"),
    ("não quero parar, quero comprar", "agent"),
    ("preciso sair agora, falamos depois", "agent"),
    ("como remover um item?", "agent"),
    ("quero falar com um atendente", "human"),
])
def test_next_price_question_respects_customer_choice(monkeypatch, signed_post, first, expected):
    db = FakeDB()
    monkeypatch.setattr(main, "enqueue", lambda messages: enqueue(messages, conn=db))
    for index, text in enumerate([first, "quanto custa o plano?", "qual o preço?"]):
        assert signed_post(notification(text, f"demo-{index}")).json() == {"enqueued": 1}
        assert run_once(conn=db)
        assert db.jobs[index + 1]["status"] == "done"
        assert bool(db.contacts[1]["opted_out_at"]) == (expected == "opt_out")
        if expected != "opt_out":
            assert db.conversations[1]["mode"] == expected
        if expected == "agent":
            assert db.messages_by_provider[f"demo-{index}"] in db.outbound_by_reply_to
        if index:
            inbound_id = db.messages_by_provider[f"demo-{index}"]
            outbound_id = db.outbound_by_reply_to.get(inbound_id)
            if expected == "agent":
                assert "demo" in db.messages[outbound_id]["body"].lower()
            else:
                assert outbound_id is None


@pytest.mark.parametrize("first", [
    "parar, obrigado", "parar 🙏", "parar agora", "pode parar",
    "stop now", "stop sending me messages",
    "quero sair dessa lista", "quero me remover da lista", "descadastrar meu número",
    "quero parar de receber essas mensagens", "quero parar de receber isso",
    "parar de enviar, por favor",
])
def test_stop_request_prevents_later_sales(monkeypatch, signed_post, first):
    db = FakeDB()
    monkeypatch.setattr(main, "enqueue", lambda messages: enqueue(messages, conn=db))
    for index, text in enumerate([first, "quanto custa?", "qual o preço?"]):
        provider_id = f"demo-{index}"
        assert signed_post(notification(text, provider_id)).json() == {"enqueued": 1}
        assert run_once(conn=db)
        assert db.jobs[index + 1]["status"] == "done"
        assert db.contacts[1]["opted_out_at"] or db.conversations[1]["mode"] == "human"
        if index:
            assert db.messages_by_provider[provider_id] not in db.outbound_by_reply_to


@pytest.mark.parametrize("first", [
    "dá para remover contato repetido da base?",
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
])
def test_uncertain_stop_is_silent_and_reversible(monkeypatch, signed_post, first):
    db = FakeDB()
    monkeypatch.setattr(main, "enqueue", lambda messages: enqueue(messages, conn=db))
    for i, text in enumerate((first, "quanto custa?", "quero comprar")):
        assert signed_post(notification(text, f"review-{i}")).json() == {"enqueued": 1}
        assert run_once(conn=db)
        assert db.jobs[i + 1]["status"] == "done"
        assert db.conversations[1]["mode"] == "human"
        assert db.contacts[1]["opted_out_at"] is None
        assert not db.outbound_by_reply_to
