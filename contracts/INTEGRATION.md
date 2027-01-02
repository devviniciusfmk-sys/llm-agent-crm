# CRM integration points

[app/main.py](../app/main.py) mounts the routers listed in
[app/wiring.py](../app/wiring.py). The [OpenAPI document](openapi.yaml)
describes the HTTP contract. The worker, agent and search service exchange
the types in [interfaces.py](interfaces.py).

| Component | Entry point | Responsibility |
| --- | --- | --- |
| Inbound messages | `app.inbound.routes.router` | Receive webhook and simulator messages. |
| Fixed rules | `app.rules.fixed_rule` | Check opt-outs and requests for a person before the model runs. |
| Worker | `python -m app.worker` | Process queued messages using the configured search service and agent. |
| Agent | `app.agent.create_agent()` | Return an answer or a proposed change for the worker to check. |
| Reads | `app.api.reads.router` | Serve data visible to the signed-in user. |
| Actions | `app.api.actions.router` | Apply requested changes. |
| Live API | `app.api.live.router` | Handle replies, takeover, tasks, metrics and server-sent events. |
| Search | `app.search.create_search(database_url)` | Find relevant passages in the document index. |
| Web app | `web/dist/` | Serve the built CRM at the application root. |

## Database and session dependencies

[app/api/deps.py](../app/api/deps.py) provides a psycopg connection per request
through `get_conn()`. The `current_user()` dependency checks the session.
The `current_writer()` dependency also checks the `X-CSRF-Token` header.

Use [001_init.sql](001_init.sql) for the schema. Run `python -m app.search.index`
to index `demo/documents`. Integration tests use the `database_url` fixture
with a disposable database configured through `TEST_DATABASE_URL`.
