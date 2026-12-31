"""Stand-ins for blocks that have not joined yet. app.wiring is the only importer."""
from __future__ import annotations

from contracts.interfaces import AgentResult, DealView, Passage, Search, Turn


class FakeSearch:
    def find(self, question: str, *, limit: int = 5) -> list[Passage]:
        return []


class FakeAgent:
    def answer(self, history: list[Turn], deal: DealView | None, search: Search) -> AgentResult:
        return AgentResult(intent="other", reply="[fake agent] Message received.")
