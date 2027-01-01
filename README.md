# LLM Agent CRM

[![CI](https://github.com/devviniciusfmk-sys/llm-agent-crm/actions/workflows/ci.yml/badge.svg)](https://github.com/devviniciusfmk-sys/llm-agent-crm/actions/workflows/ci.yml)

I built this CRM so a seller can see why a deal is about to move. When a customer
asks for a proposal on WhatsApp, the seller sees the exact message beside the
suggested change. The card stays put until someone approves it.

For questions about the product, the agent looks up a passage in the company
documents. The seller can read the source in the conversation.

Sol do Pampa is a fictional solar company. All the people and deals in this demo
are made up.

**[Open the live demo](https://ambern.dev/crm/)**: eight recorded steps in the browser, in
English and Portuguese. It runs no model and needs no sign-in.

![A customer asks a question, the agent answers with a source, and a seller approves the move and then undoes it](docs/images/walkthrough.gif)

## Screens

The screens are in English and Portuguese. The sample customers write in Portuguese.

**Board.** A tag shows which deals have a change waiting for approval.

![Board with four sales stages and the value of each stage](docs/images/board.png)

**Conversation.** The answer shows its source. The suggested move stays below the
chat until someone reviews it.

![Conversation with a cited answer and a suggested stage change](docs/images/conversation.png)

**Approval.** The seller reads the customer's words before deciding.

![Approval with the customer's message highlighted](docs/images/approval.png)

**On a phone.** The same three screens at 360 pixels wide.

![Board, conversation and approval on a phone](docs/images/phone.png)

## How a message reaches the board

```mermaid
flowchart TD
    A[Customer message] --> B{Check fixed rules}
    B -->|Opt out| C[Stop automatic messages]
    B -->|Needs a person| D[Hand off to a seller]
    B -->|No match| R[Search company documents]
    R --> M[Ask the model with the retrieved passages]
    M --> V{Does the response match the schema?}
    V -->|No| D
    V -->|Yes| T{What did the model suggest?}
    T -->|Product answer| E{Can the app verify the passage?}
    E -->|Yes| F[Reply with a source]
    E -->|No| D
    T -->|Proposed move| G{Does the quote match the customer message?}
    G -->|No| K[Discard the proposal]
    G -->|Yes| H{Seller reviews the change}
    H -->|Approve| I[Move the card and record the change]
    H -->|Reject| J[Keep the current stage]
```

## Run the demo

You need Docker with Compose.

```bash
docker compose up --build
```

Open <http://localhost:8000/entrar>. Sign in as `ana@demo.test` for the
walkthrough. The other accounts are `bruno@demo.test` (seller) and
`marta@demo.test` (manager). The seed log shows the password generated on the
first run.

```bash
docker compose logs seed
```

To choose the password yourself, set `DEMO_PASSWORD` before the first run.

```bash
DEMO_PASSWORD="sol-do-pampa-demo" docker compose up --build
```

The default demo needs no API key. It uses a scripted model and a WhatsApp
simulator. Replies stay on your machine. The sample data resets daily.

For a real OpenAI-compatible model, set `LLM_BASE_URL`, `LLM_API_KEY` and `LLM_MODEL` together.

## Walkthrough

Send this question from the demo customer through the local simulator.

```bash
curl -X POST http://localhost:8000/simulator/messages \
  -H "Content-Type: application/json" \
  -d '{"phone": "+5553999990000", "name": "Cliente DEMO", "body": "Qual é a garantia dos painéis?"}'
```

1. Open **Conversations** and select **Cliente DEMO**. Check the answer about the
   panel warranty against its source.
2. Send `Pode mandar a proposta, minha conta é 600 reais.` from the same number.
   The agent suggests moving the deal and quotes the customer's message.
3. Open **Approvals**, check the quote and approve the change. Find the
   card in **Board**.
4. Send `quero falar com um atendente` to hand the chat to a person.
5. Open the card history to see who moved the deal. You can undo only the
   last change to that card.

To test the first two steps without a browser, run this on fresh demo data
instead of the walkthrough. Use the password from the seed log if you let the
app generate it.

```bash
docker compose exec -e DEMO_PASSWORD="sol-do-pampa-demo" api python -m demo.seed.smoke
```

## Rules the code enforces

- The app checks for known opt-out commands and requests for a person before calling the model.
- The model can return a JSON object alone or in one triple-backtick block with
  an optional `json` label. The same schema applies to the entire body. Extra
  prose and multiple blocks fail validation.
- When a model reply fails schema validation, the worker hands the chat to a person
  and queues one fixed notice without retrying the model. It discards the model text.
  The notice uses language cues in the current customer message, then earlier customer
  messages in that chat. Ambiguous text can be misclassified. The default is Portuguese.
  Timeouts and quota errors still follow the retry policy.
- The agent suggests a change. The app checks it before a seller can approve it.
- A proposal is dropped unless its quote is in that customer's message, character for character.
- Won, lost, discounts and deadlines are left to a person.
- Sellers do not see the deals of other sellers.

## Develop

```bash
pip install -r requirements.txt -r requirements-dev.txt
TEST_DATABASE_URL=postgresql://... pytest -q -rs
```

`scripts/integration-test.sh` starts a throwaway database by itself. Screens are in `web/`.
The design is in [docs/ARCHITECTURE.md](docs/ARCHITECTURE.md) and the API in
[contracts/openapi.yaml](contracts/openapi.yaml).

## Limits

- **Opt-out.** Use an exact command like `parar` or `sair`. The rules also match
  some longer phrases. The fixed rules do not stop automatic messages for
  `não me procure mais`, `no more messages` or `darme de baja`. They also
  stop messages by mistake for `não sei se quero parar`.
- **Document search.** The app combines PostgreSQL text search with vectors
  built by hashing words. It can miss a passage when a customer uses different
  words from the document. In two tests on PostgreSQL, search found the right
  passage for **7 of 16** questions in the first set and **8 of 16** in a new
  set. A question about renting panels brought back warranty information.
- **Live model test.** I tried a free model (`particle-ai/particle-1:free`) on
  12 questions worded much like the documents. The CRM answered **11 of 12**
  correctly with a source and passed one to a person. This test measured
  answers with the worker and document search running in memory. The separate
  PostgreSQL tests above measured which passages the search returned.
- **Sources.** The worker checks a direct quote against one stored passage and
  sends the full passage in its original language to keep the conditions intact.
  A title alone, a translation or a correct paraphrase can still go to a person.
  Even an exact quote can come from an outdated or irrelevant document.
  For some price and contact questions the app uses the source wording. If the
  model adds a claim after a complete quote, the app can send just the passage
  and ask a person to take over.
- **Saved changes.** The app confirms only what it saved. If one of two requests
  succeeds, the reply names it and passes the rest to a person. A follow-up
  needs a deal card. A rollback leaves no confirmation. The model can still
  miss a request.
- **Missing details.** If the model omits `customer_request` or returns `null`,
  the worker withholds the model's text and calls a person. An explicit `none`
  means the model saw no request. The worker checks changes and follow-ups
  separately. A title or a delay alone can signal a follow-up.
- **Deployment.** Each installation serves one company. The demo never sends
  messages through Meta. Keep the Compose setup off the public internet. Each
  API process tracks sign-in attempts in memory. Behind a proxy, configure
  `--forwarded-allow-ips` in Uvicorn.

## How I organized the work

I fixed the API contract before implementation so each part could be built and
reviewed separately. The contract and database schema are in [contracts/](contracts/).
