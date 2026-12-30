"""B1 and B2 together. Skipped until block B2 is in the tree."""

from __future__ import annotations

import json

import pytest

from contracts.interfaces import DealView, Passage, Turn

pytest.importorskip("app.agent.policy")

from app.agent.graph import GraphAgent  # noqa: E402

HISTORY = [Turn(1, "customer", "quero uma proposta de instalação")]
DEAL = DealView(1, 1, "new", 100_000)


class Search:
    def find(self, question: str, *, limit: int = 5) -> list[Passage]:
        return [Passage(7, "Propostas", "Como pedir", "Fazemos proposta após a visita.", 0.9)]


def run(*changes: dict[str, object], text: str = "Fazemos proposta após a visita."):
    class Model:
        def complete(self, messages):
            return json.dumps(
                {"intent": "sales_interest", "reply": text, "source_chunk_ids": [7], "changes": list(changes)}
            )

    return GraphAgent(Model()).answer(HISTORY, DEAL, Search())


def change(action: str, quote: str = "quero uma proposta", **fields: object) -> dict[str, object]:
    return {"action": action, "evidence_message_id": 1, "evidence_quote": quote, **fields}


def test_change_with_real_evidence_is_kept():
    result = run(change("move_stage", stage_key="proposal"))
    assert [c.stage_key for c in result.changes] == ["proposal"]
    assert result.source_chunk_ids == (7,)


def test_quote_that_is_not_in_the_message_is_discarded():
    assert run(change("move_stage", "quero comprar hoje", stage_key="proposal")).changes == ()


@pytest.mark.parametrize(
    "draft",
    [
        change("move_stage", stage_key="won"),
        change("move_stage", stage_key="lost"),
        change("mark_won"),
        change("discount"),
        change("set_value", value_cents=50_000),
    ],
)
def test_won_lost_and_discount_never_leave(draft):
    result = run(draft)
    assert result.changes == () and result.handoff


def test_a_rejected_change_with_no_text_calls_a_person():
    class Model:
        def complete(self, messages):
            return json.dumps(
                {
                    "intent": "sales_interest",
                    "reply": None,
                    "changes": [
                        {
                            "action": "move_stage",
                            "stage_key": "proposal",
                            "evidence_message_id": 1,
                            "evidence_quote": "essa frase nao esta na mensagem",
                        }
                    ],
                }
            )

    result = GraphAgent(Model()).answer(HISTORY, DEAL, Search())
    assert result.changes == ()
    assert result.handoff is True
    assert result.reply == "Vou chamar uma pessoa da equipe para cuidar disso."
    assert "Anotei" not in (result.reply or "")


def test_reply_that_grants_a_discount_is_replaced():
    result = run(text="Dou um desconto de 10% para você.")
    assert "desconto de 10" not in (result.reply or "")
    assert result.handoff and result.source_chunk_ids == ()
