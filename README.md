# Ambern CRM

[![CI](https://github.com/devviniciusfmk-sys/llm-agent-crm/actions/workflows/ci.yml/badge.svg)](https://github.com/devviniciusfmk-sys/llm-agent-crm/actions/workflows/ci.yml)

A customer asks for a quote on WhatsApp. The seller answers, but the deal stays
in **Qualifying** because updating the pipeline is a separate task.

I built Ambern CRM to put that decision next to the message. The agent suggests
moving the deal to **Proposal** and highlights the customer's exact words.
A person checks the evidence and approves or rejects the move.

**[Try Ambern CRM](https://ambern.dev/crm/)** · [Watch the MP4](docs/images/approve-undo.mp4)

Example Solar, its customers and their deals are fictional. The browser demo
uses recorded replies. It needs no sign-in, calls no live model and sends no
WhatsApp messages. Reload the page to reset your changes.

## Try a decision

1. Open Maya Brooks's deal in **Pipeline**. Find the highlighted question
   “Can you send me a quote?”
2. Choose **Approve**. Maya's card moves from **Qualifying** to **Proposal**.
3. In **Activity**, choose **Undo** on the latest change to move it back.

![Maya's highlighted request, approval, the move to Proposal and Undo](docs/images/approve-undo.gif)

## Inside the workspace

**Home** shows the value in each stage, recent agent activity and follow-ups due today.

![Home with pipeline totals and work due today](docs/images/home.png)

**Pipeline** keeps the deal, the customer's message and the proposed change together.

![Pipeline with Maya Brooks's deal open beside the cards](docs/images/pipeline.png)

**Conversations** shows where the answer came from. Open the source on Maya's
financing reply to check the minimum down payment and repayment period.

![Maya's conversation about financing a residential solar system](docs/images/conversations.png)

**Agent** collects pending decisions. I can check the quote, approve or reject
a suggestion, and look up earlier decisions.

![Agent queue with the customer's words beside the proposed move](docs/images/agent.png)

**Pipeline on a phone**

<img src="docs/images/pipeline-mobile.png" width="360" alt="Pipeline at a phone width of 360 pixels">

## Run it locally

### Try the sample workspace

I use Node.js 24 for the web app. From the repository root, run the following
commands in a shell that supports inline environment variables.

```sh
cd web
npm install
VITE_FAKE_API=1 npm run dev
```

Open the local URL printed by Vite and choose **Pipeline**. Select Maya Brooks
to try the decision above. The sample workspace keeps changes in memory while
you navigate between screens.

### Run the API, worker and database

For the full application, run Docker with the Compose plugin from the repository root.

```sh
docker compose up --build
```

Open [the local sign-in page](http://localhost:8000/sign-in). Sign in as
`morgan@demo.test` for the manager view or as `avery@demo.test` or
`ben@demo.test` for a seller's view. Set `DEMO_PASSWORD` before the first start.
If you leave it unset, the seed service generates one on first use. Keep its
logs private.

The browser demo and the database share the Example Solar catalog. It has
30 deals in US dollars, 12 conversations, 14 tasks and three pending proposals.
The sample phone numbers use the fictional 555-01xx range. The browser demo
uses a fixed date. The full application shifts the timeline to the time of
seeding. Both display US Central time.

Compose uses a separate `example-solar` volume. It leaves earlier volumes
untouched and does not migrate existing data. A daily reset restores sample
business data at 06:00 UTC by default. Accounts and sessions persist.

By default, Compose runs a scripted model and a WhatsApp simulator. It needs
no API key. To connect an OpenAI-compatible model, configure `LLM_BASE_URL`,
`LLM_API_KEY` and `LLM_MODEL` together.

## How I handle incoming messages

The worker checks opt-outs and requests for a person before calling the model.
For product questions, it looks up passages in the company's documents. For a
proposed change, it checks the agent's quote against the customer's message
character for character.

```mermaid
flowchart TD
    A[Customer message] --> B{Fixed rule}
    B -->|Opt out| C[Stop automatic messages]
    B -->|Needs a person| D[Hand off to a seller]
    B -->|No match| R[Search company documents]
    R --> M[Ask the model with the retrieved passages]
    M --> V{Valid response?}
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

The agent leaves won and lost decisions, discounts and deadlines to people.
Sellers cannot see another seller's deals. Only the most recent reversible
change on a card can be undone.

## What I measured

**Historical search results**

Both retrieval runs and the live-model test below used the previous documents.
I have not measured accuracy on the six English Example Solar documents yet.

In two PostgreSQL runs, I measured **7 of 16** on the first set and **8 of 16**
on a fresh set. Search combines PostgreSQL text search with vectors built by
hashing words. A different choice of words can send it to the wrong document.
A question about renting panels brought back warranty information.

In a separate test with a live model (`particle-ai/particle-1:free`), the CRM
answered **11 of 12** questions correctly with a source and passed one to a
person. I used questions worded much like the documents and ran the worker and
search in memory. This test measured complete answers. The PostgreSQL runs
measured passage retrieval.

## Limits

- **Sources.** The worker checks a direct quote against a stored passage and
  sends the full passage in its original language. A correct paraphrase,
  translation or title alone can still trigger a handoff. Even an exact quote
  can come from an outdated or irrelevant document. For some price and contact
  questions the app uses the source wording. If the model adds a claim after a
  complete quote, the app can send just the passage and request human review.
- **Opt-outs.** Fixed rules recognize commands such as `stop` and
  `unsubscribe` and some longer phrases. They can miss indirect requests
  like `no more messages` and can mistake an uncertain statement for a
  request to unsubscribe. The worker also recognizes specific Portuguese
  and Spanish customer phrases. Coverage varies by language.
- **Model output.** The worker accepts a single JSON object, optionally inside
  one fenced code block labeled `json` or left unlabeled. Extra prose or
  multiple blocks fail validation. On invalid output the worker discards the
  reply, queues a fixed notice and hands the chat to a person without retrying
  the model. It infers the notice language from current and earlier messages.
  Replies and fixed notices default to English when the language is unknown.
  Ambiguous text can be misclassified. Timeouts and quota errors follow the retry policy.
- **Saved changes.** The app confirms only what it saved. If one of two
  requests succeeds, the reply identifies it and sends the rest to a person.
  A follow-up needs a deal card. A rollback leaves no confirmation. The model
  can still miss a request.
- **Missing details.** If `customer_request` is missing or `null`, the worker
  withholds the reply and requests human help. An explicit `none` means the
  model saw no request. The worker checks changes and follow-ups separately.
  A title or delay alone can signal a follow-up.
- **Deployment.** Each installation serves one company. The demo never sends
  messages through Meta. Keep the Compose setup off the public internet.
  Each API process tracks sign-in attempts in memory. Behind a proxy,
  configure `--forwarded-allow-ips` in Uvicorn.

## Development

I keep the [architecture](docs/ARCHITECTURE.md), [integration guide](contracts/INTEGRATION.md),
[API contract](contracts/openapi.yaml)
and [database schema](contracts/001_init.sql) alongside the code.

With Python 3.11 and a disposable PostgreSQL instance with pgvector, set
`TEST_DATABASE_URL` and run the following commands from the repository root.

```sh
pip install -r requirements.txt -r requirements-dev.txt
pytest -q -rs
```

Alternatively, `scripts/integration-test.sh` starts a disposable database.
For the web tests and TypeScript build, run the following from the repository root.

```sh
cd web
npm install
node --test tests/*.test.mjs tests/*/*.test.mjs tests/replay.test.js
npm run build
```

[CI](.github/workflows/ci.yml) also runs the board and conversation checks in
Chromium and exercises the compiled demo under `/crm/`.
