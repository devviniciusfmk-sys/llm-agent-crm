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
        change = _proposal_change(payload)
        # A customer who already has a card keeps the silent proposal from the README.
        # A new customer needs sales_interest so the worker opens a card in Novo.
        # Quoting a found document keeps that customer with the agent.
        if payload.get("deal") is not None:
            return {"intent": "other", "reply": None, "changes": [change]}
        documents = payload.get("documents") or []
        if not documents:
            return {"intent": "sales_interest", "reply": None, "changes": [change]}
        best = documents[0]
        return {
            "intent": "sales_interest",
            "reply": best["body"],
            "source_chunk_ids": [best["chunk_id"]],
            "changes": [change],
        }
    if payload["documents"]:
        best = payload["documents"][0]
        return {
            "intent": "support",
            "reply": best["body"],
            "source_chunk_ids": [best["chunk_id"]],
        }
    return {"intent": "support", "reply": None, "handoff": True}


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
