# LLM Agent CRM

[![CI](https://github.com/devviniciusfmk-sys/llm-agent-crm/actions/workflows/ci.yml/badge.svg)](https://github.com/devviniciusfmk-sys/llm-agent-crm/actions/workflows/ci.yml)

A small LangGraph state machine for sales conversations: it reads a message, decides the intent, replies, and moves the lead to the right stage or to a person.

This is a from-scratch reference build of the conversation flow. **It does not call an LLM yet.** Intent comes from rules and replies come from templates, so every path is predictable and easy to test. The reply step is the place where a model would plug in.

## How it works

```mermaid
flowchart LR
  W["POST /webhook"] --> C["classify_intent<br/>regex rules + confidence"]
  C --> E["enrich_context<br/>placeholder"]
  E --> R["generate_reply<br/>template or escalate"]
  R --> U["update_crm<br/>history + lead stage"]
  U --> DB[("In-memory CRM")]
```

| Intent | What happens |
|---|---|
| `sales_interest` | Sends the offer reply and moves the lead to qualifying |
| `support` | Confirms the issue and asks for details |
| `human_handoff` | Escalates to a person |
| `opt_out` | Confirms and marks the lead as opted out |
| `unclear` | Asks a question and escalates, because confidence is below 0.5 |

Opt-out is checked first, so a message that also mentions price still unsubscribes the person.

## Run it

```bash
pip install -r requirements.txt
uvicorn app.main:app --reload
```

No API key is needed.

```bash
curl -X POST http://localhost:8000/webhook \
  -H "Content-Type: application/json" \
  -d '{"phone": "+5553999990000", "name": "Ana", "message": "Quanto custa o plano?"}'
```

## Tests

```bash
pip install -r requirements.txt -r requirements-dev.txt
pytest -q
```

21 tests cover the rules, the graph, the replies, the CRM and the API. CI runs them with Ruff on every push.

## What is missing

- **LLM:** no model call for unclear messages or for writing replies.
- **WhatsApp:** `GET /webhook` answers Meta's verification request, but `POST /webhook` takes the simple JSON above, not Meta's real payload, and does not check its signature.
- **Storage:** leads live in memory and are lost on restart. The CRM is behind an interface, so a PostgreSQL version can replace it.

## Stack

Python, LangGraph, FastAPI, Pydantic, pytest.
