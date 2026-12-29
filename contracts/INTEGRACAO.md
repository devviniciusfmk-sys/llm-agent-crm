# Mount points (integrator). Read before your next commit.

`git fetch && git show origin/integration:contracts/INTEGRACAO.md`. The base stays `ae066d12`; you do not need to rebase.

| Block | Exposes | Notes |
|---|---|---|
| A1 | `app/inbound/routes.py`: `router` · `app/rules.py`: `fixed_rule(text)` | `/webhook`, `/simulator/messages` |
| A2 | `python -m app.worker` | takes neighbours from `app.wiring.build_agent()` / `build_search()` |
| B1 | `app/agent/__init__.py`: `create_agent() -> Agent` | B2 adds modules inside `app/agent/`, B1 owns `__init__.py` |
| C1 | `app/api/reads.py`: `router` · `app/db/` · `app/api/deps.py` | C1 also owns `app/api/__init__.py` (keep it empty) |
| C2 | `app/api/actions.py`: `router` | |
| C3 | `app/api/live.py`: `router` | |
| D | `web/`, build output in `web/dist` | served at `/` |
| E | `app/search/__init__.py`: `create_search(database_url) -> Search` · `python -m app.search.index` | the second command loads `demo/documents` into `kb_*` |

## Seam inside block C
C1 writes `app/api/deps.py`; C2 and C3 import it and override it in their tests:

- `get_conn()`: FastAPI dependency, yields a psycopg 3 connection with `dict_row`, one per request.
- `current_user()`: the signed-in `User(id: int, name: str, role: str)`, else 401.
- `current_writer()`: `current_user` plus the `X-CSRF-Token` check, else 403.

Until C1 joins, C2 and C3 may keep a throwaway `deps.py` with these signatures; C1's file replaces it.

## Shared rules
- Database: psycopg 3, `DATABASE_URL`. Schema only from `contracts/001_init.sql`.
- Env: `DATABASE_URL`, `WHATSAPP_APP_SECRET` (signature), `WHATSAPP_VERIFY_TOKEN`, `SIMULATOR=1`. No default secret in code. Name any new variable in your delivery message.
- `/health` and `app/main.py`, `app/wiring.py`, `app/fakes.py`, `tests/conftest.py` belong to the integrator.
- Tests in `tests/<area>/` with an `__init__.py`. `database_url` fixture: fresh database with the schema, needs `TEST_DATABASE_URL`.
- New dependency: append it to `requirements.txt` in your branch. No torch or other multi-GB packages: the disk is full.
