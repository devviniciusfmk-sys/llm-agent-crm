# Architecture

```mermaid
flowchart LR
  WA["WhatsApp or simulator"] -->|signature checked| API["FastAPI"]
  API --> DB[("PostgreSQL + pgvector")]
  DB -->|job table| W["Worker"]
  W --> R["Fixed rules<br/>stop / person"]
  R --> S["Document search"]
  S --> M["Model<br/>structured output"]
  M --> P["Policy"]
  P -->|reply, new deal, task| DB
  P -->|needs approval| Q["Proposals"]
  Q -->|a person approves| DB
  DB -->|server-sent events| UI["Web screens"]
  UI --> API
```

| Folder | What it holds |
|---|---|
| `app/inbound/`, `app/rules.py` | webhook, simulator, fixed rules |
| `app/worker/` | job queue, sending, the 24 hour window |
| `app/agent/` | model call, evidence check, policy |
| `app/search/` | document search |
| `app/api/`, `app/db/` | sign-in, board, conversations, live events |
| `contracts/` | database schema, OpenAPI, interfaces between blocks |
| `demo/` | invented documents and data, fake model |

## Decisions

| Decision | Why | What it costs |
|---|---|---|
| PostgreSQL holds data, vectors and the queue | one service to run; message and job share a transaction | not for very high volume |
| The webhook stores and answers; the worker thinks later | a slow model does not make Meta resend | one more process |
| Server-sent events | the browser only listens | writes go over HTTP |
| The model has no write tool | customer text is data, never a command | changes wait for a person |
| Card changes carry a version | two people on one card: one succeeds, one gets a conflict | the loser reloads the card |

Deal history is append-only: undo adds a new event.
