"""Customer language on the worker path: the sent text and the final mode come from the database."""
from __future__ import annotations

import json

import pytest

from app.agent.graph import GraphAgent
from app.agent.llm import UnconfiguredModel
from app.rules import fixed_rule
from tests.worker.test_db import _HANDOFF_TEXT, _drain, _out_mode, _seed, connect

# Body, language the model reports, language expected when it reports none.
SENTENCES = [
    ("Could you review the green plan?", "en", "en"),
    ("¿Pueden revisar el plan amarillo?", "es", "es"),
    ("Me gustaría saber sobre el techo de mi casa", "es", "es"),
    ("Can you check my roof", "en", "en"),
    ("O inversor mostra please wait na tela", "pt", "pt"),
    ("Tenho uma casa em Buenos Aires e outra aqui", "pt", "pt"),
    ("Me ajuda com o telhado, please", "pt", "pt"),
    ("Hello, quero falar com vendedor", "pt", "pt"),
    ("A tela mostra check the grid e não liga", "pt", "pt"),
    ("What is the warranty of your panels?", "en", "en"),
    ("Tengo una casa y quiero saber la garantía", "es", "es"),
    ("Meu filho mora em Los Angeles, vocês atendem lá?", "pt", "pt"),
    # The words say one language and the model another: the model wins.
    ("Quero saber a garantia", "en", "pt"),
    ("What is the warranty of your inverter?", "pt", "en"),
]


class _Model:
    def __init__(self, *, report: bool):
        self.report = report

    def complete(self, messages):
        body = json.loads(messages[-1]["content"])["customer_message"]
        answer = {"intent": "other", "reply": None, "handoff": True, "customer_request": "none"}
        if self.report:
            answer["language"] = next(language for text, language, _ in SENTENCES if text == body)
        return json.dumps(answer)


def _check(database_url, agent, expected: dict[str, str], *, rule=fixed_rule):
    phones = {body: f"+55119772{index:05d}" for index, body in enumerate(expected)}
    with connect(database_url) as conn:
        for body, phone in phones.items():
            _seed(conn, body, phone=phone)
        conn.commit()
        _drain(conn, agent, len(phones) * 2, rule=rule)
        for body, language in expected.items():
            outbound, mode, count = _out_mode(conn, phones[body])
            assert count == 1, body
            assert outbound["status"] == "sent", body
            assert outbound["body"] == _HANDOFF_TEXT[language], body
            assert mode == "human", body


@pytest.mark.parametrize("report", [True, False], ids=["with-language", "without-language"])
def test_the_model_language_wins_and_the_words_fill_a_missing_one(database_url, report):
    expected = {
        body: reported if report else detected for body, reported, detected in SENTENCES
    }
    _check(database_url, GraphAgent(_Model(report=report)), expected)


def test_person_requests_without_a_model(database_url):
    expected = {
        "Hello, quero falar com vendedor": "pt",
        "quero falar com vendedor, please": "pt",
        "Hi, I want to talk to a person": "en",
        "Hola, quiero hablar con un vendedor": "es",
    }
    _check(database_url, GraphAgent(UnconfiguredModel()), expected)
