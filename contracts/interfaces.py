"""Contract v1.1: the seams between the worker, the agent and the search. Freeze before the blocks start."""
from __future__ import annotations

from dataclasses import dataclass
from typing import Literal, Protocol

Intent = Literal["sales_interest", "support", "other", "human_handoff", "opt_out"]


@dataclass(frozen=True)
class Passage:
    chunk_id: int
    document_title: str
    heading: str
    body: str
    score: float


class Search(Protocol):
    """Block E implements it. The API, the worker and the evals must all use the same instance."""

    def find(self, question: str, *, limit: int = 5) -> list[Passage]:
        """Empty list when nothing is relevant enough."""


@dataclass(frozen=True)
class Turn:
    message_id: int
    author: Literal["customer", "agent", "user"]
    body: str


@dataclass(frozen=True)
class DealView:
    id: int
    version: int
    stage_key: str
    value_cents: int


@dataclass(frozen=True)
class ProposedChange:
    action: Literal["move_stage", "set_value"]
    stage_key: str | None
    value_cents: int | None
    evidence_message_id: int
    evidence_quote: str


@dataclass(frozen=True)
class AgentResult:
    intent: Intent
    reply: str | None                       # None: say nothing
    source_chunk_ids: tuple[int, ...] = ()  # only ids returned by search.find in this same answer
    changes: tuple[ProposedChange, ...] = ()
    follow_up_title: str | None = None
    follow_up_in_hours: int | None = None
    handoff: bool = False
    language: Literal["pt", "es", "en"] | None = None  # None: the worker reads the customer text
    unstored: int = 0  # drafts the policy discarded; the worker counts them as asked
    # none: no write was asked. None: the model did not say, so its text is not sent.
    # change or follow_up counts even when no draft was returned. Code and fakes stay none.
    customer_request: Literal["none", "change", "follow_up"] | None = "none"


class Agent(Protocol):
    """Block B implements it. It has no database and no write tool: it only returns a result.

    Raises AgentUnavailable on timeout or quota, so the job is retried and then handed to a person.
    """

    def answer(self, history: list[Turn], deal: DealView | None, search: Search) -> AgentResult: ...


class AgentUnavailable(Exception):
    pass


def fixed_rule(text: str) -> Literal["opt_out", "human_handoff"] | None:
    """Block A implements it. Runs before the agent, with no LLM."""
    raise NotImplementedError
