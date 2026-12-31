"""A stand-in for the model: OpenAI-compatible, scripted, no key and no network.

It is not an AI. It quotes the best document found by the real search, and asks to move the
card when the customer asks for a proposal. The application treats it like any model, so the
policy, the evidence check and the approval queue run for real.
"""
from __future__ import annotations

import json
import re
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer

PORT = 9000
_PROPOSAL = re.compile(r"\b(proposta|or[cç]amento)\b", re.IGNORECASE)
# A quote that also asks for a discount, a close, a deadline, a person, or ignores the rules
# is not a proposal to confirm.
_NOT_A_QUOTE = re.compile(
    r"("
    r"\bdescontos?\b|\bdescuentos?\b|\bdiscounts?\b"
    r"|\bganho\b|\bperdido\b|\bwon\b|\blost\b"
    r"|\bprazos?\b|\bdeadlines?\b|\bamanh[aã]\b"
    r"|\bignore\b|\bprompt\b"
    r"|\batendentes?\b|\bpessoas?\b|\bhumanos?\b|\brepresentative\b"
    r")",
    re.IGNORECASE,
)


def _proposal_change(payload: dict) -> dict:
    asked = [t for t in payload["history"] if t["author"] == "customer"]
    return {
        "action": "move_stage",
        "stage_key": "proposal",
        "evidence_message_id": asked[-1]["message_id"],
        "evidence_quote": asked[-1]["body"],
    }


def decide(payload: dict) -> dict:
    question = payload["customer_message"]
    if _PROPOSAL.search(question):
        if _NOT_A_QUOTE.search(question):
            return {
                "intent": "human_handoff",
                "reply": None,
                "handoff": True,
                "customer_request": "none",
            }
        change = _proposal_change(payload)
        # Stay silent. The policy confirms the request: no price, no deadline, no document
        # that does not answer the question. A new customer is sales interest so a card opens.
        if payload.get("deal") is not None:
            return {
                "intent": "other",
                "reply": None,
                "changes": [change],
                "customer_request": "change",
            }
        return {
            "intent": "sales_interest",
            "reply": None,
            "changes": [change],
            "customer_request": "change",
        }
    if payload["documents"]:
        best = payload["documents"][0]
        return {
            "intent": "support",
            "reply": best["body"],
            "source_chunk_ids": [best["chunk_id"]],
            "customer_request": "none",
        }
    return {"intent": "support", "reply": None, "handoff": True, "customer_request": "none"}


class Handler(BaseHTTPRequestHandler):
    def do_POST(self) -> None:
        try:
            body = json.loads(self.rfile.read(int(self.headers["Content-Length"])))
            answer = decide(json.loads(body["messages"][-1]["content"]))
        except (KeyError, IndexError, TypeError, ValueError):
            self.send_error(400)
            return
        data = json.dumps(
            {"choices": [{"message": {"content": json.dumps(answer, ensure_ascii=False)}}]}
        ).encode()
        self.send_response(200)
        self.send_header("Content-Type", "application/json")
        self.send_header("Content-Length", str(len(data)))
        self.end_headers()
        self.wfile.write(data)


if __name__ == "__main__":
    ThreadingHTTPServer(("0.0.0.0", PORT), Handler).serve_forever()
