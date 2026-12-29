# LLM Agent CRM

A local WhatsApp intake demo with synthetic contacts, PostgreSQL and a rule-based LangGraph worker.

## Run locally

Supply three environment variables in your shell or local Compose environment: `POSTGRES_PASSWORD` for the database, `WHATSAPP_APP_SECRET` for signed deliveries and a separate `WHATSAPP_VERIFY_TOKEN` for the subscription handshake. For an isolated demo generate fresh local values. Keep the values out of Git.

```sh
docker compose up --build
```

The API listens at `http://127.0.0.1:8000`. PostgreSQL initializes the schema on the first start with a new volume. `GET /health` reports the number of conversations waiting for a person.

## How I built it

The API verifies the Meta subscription challenge on `GET /webhook`. For a POST it checks the raw body against `X-Hub-Signature-256` with the app secret. An invalid or missing signature returns 401. It reads text messages from `entry[].changes[].value.messages[]`, matches contact names by WhatsApp ID, and acknowledges status notifications without creating jobs.

The API commits the inbound messages and their jobs together before returning 200. The worker takes the earliest ready job for a contact and records its reply in the database. Unique message IDs prevent a redelivery from queuing another turn. The reply and job completion commit together.

The worker handles opt-out and handoff before sending any further sales replies. A clear request to stop persists on the contact. An ambiguous stop request switches the conversation to human mode without sending a reply or permanently unsubscribing the contact. Cancelling an order or payment keeps the contact active. A conversation in human mode stays silent until returned to agent mode. Neither event moves a deal. Replies use rules and templates. Outbound messages stay in the local outbox. The demo does not contact WhatsApp or an LLM.

## Offline tests

With the dependencies from `requirements.txt` and `requirements-dev.txt` installed:

```sh
python -m pytest -q
```

The suite uses synthetic signed payloads, an in-process HTTP client and a queue test double. A live PostgreSQL run is a separate integration check.
